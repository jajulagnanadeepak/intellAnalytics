"""Accounts, saved views, schedules and the audit trail."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.core.security import COOKIE_NAME, MIN_PASSWORD_LENGTH, ROLES, SELF_SERVICE_ROLE, areas_of, create_token
from app.models import AuditEvent, ReportSchedule, SavedView, User
from app.schemas.platform import (
    AuditEventOut,
    AuthConfigOut,
    LoginRequest,
    PasswordChange,
    RegisterRequest,
    SavedViewIn,
    SavedViewOut,
    ScheduleIn,
    ScheduleOut,
    TokenOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import audit_service
from app.services.auth_service import AuthService
from app.services.schedule_service import next_run

auth = APIRouter(prefix="/auth", tags=["accounts"])
router = APIRouter(tags=["accounts"])


def _user(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, full_name=u.full_name, role=u.role, role_label=ROLES[u.role]["label"], areas=sorted(areas_of(u.role)),
                   is_active=u.is_active, last_login_at=u.last_login_at)


def _set_cookie(response: Response, settings: Settings, user: User, remember: bool = True) -> None:
    # Without "remember me" the cookie has no lifetime, so the browser drops it when it closes. The token expires either way.
    response.set_cookie(COOKIE_NAME, create_token(settings, user.id, user.token_version), max_age=settings.session_hours * 3600 if remember else None,
                        httponly=True, secure=settings.is_production, samesite="lax", path="/")


# ---------------------------------------------------------------------- session
@auth.post("/login", response_model=UserOut, summary="Sign in (sets an HttpOnly session cookie)")
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    user = AuthService(db, settings).sign_in(body.email, body.password)
    _set_cookie(response, settings, user, body.remember)
    return _user(user)


@auth.get("/config", response_model=AuthConfigOut, summary="What the sign-in pages may offer")
def auth_config(settings: Settings = Depends(get_settings)) -> AuthConfigOut:
    return AuthConfigOut(registration_open=settings.registration_open, min_password_length=MIN_PASSWORD_LENGTH, session_hours=settings.session_hours)


@auth.post("/register", response_model=UserOut, status_code=201, summary="Create your own account (read-only viewer role) and sign in")
def register(body: RegisterRequest, response: Response, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not settings.registration_open:
        raise PermissionDeniedError("Sign-up is closed. Ask an administrator for an account.")
    user = AuthService(db, settings).create(body.email, body.full_name, SELF_SERVICE_ROLE, body.password)
    audit_service.record("register", user)
    _set_cookie(response, settings, user)
    return _user(user)


@auth.post("/token", response_model=TokenOut, summary="Bearer token for API clients")
def token(body: LoginRequest, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    user = AuthService(db, settings).sign_in(body.email, body.password)
    return TokenOut(access_token=create_token(settings, user.id, user.token_version), expires_in=settings.session_hours * 3600)


@auth.post("/logout", status_code=204, summary="End this browser session")
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


@auth.get("/me", response_model=UserOut, summary="The signed-in user and what the role may see")
def me(user: User = Depends(current_user)):
    return _user(user)


@auth.post("/password", status_code=204, summary="Change your password; ends all other sessions")
def change_password(body: PasswordChange, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db),
                    settings: Settings = Depends(get_settings)) -> None:
    AuthService(db, settings).change_password(user, body.current_password, body.new_password)
    audit_service.record("password_change", user)
    _set_cookie(response, settings, user)


# ---------------------------------------------------------------------- administration
@router.get("/users", response_model=list[UserOut], summary="All accounts")
def users(_: User = Depends(require("admin")), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return [_user(u) for u in AuthService(db, settings).list_users()]


@router.post("/users", response_model=UserOut, status_code=201, summary="Create an account")
def create_user(body: UserCreate, admin: User = Depends(require("admin")), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    created = AuthService(db, settings).create(body.email, body.full_name, body.role, body.password)
    audit_service.record("user_create", admin, detail={"email": created.email, "role": created.role})
    return _user(created)


@router.patch("/users/{user_id}", response_model=UserOut, summary="Change role or access")
def update_user(user_id: int, body: UserUpdate, admin: User = Depends(require("admin")), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    updated = AuthService(db, settings).update(user_id, role=body.role, is_active=body.is_active, acting=admin)
    audit_service.record("user_update", admin, detail={"email": updated.email, **body.model_dump(exclude_none=True)})
    return _user(updated)


@router.get("/audit", response_model=list[AuditEventOut], summary="Audit trail, newest first")
def audit(action: str | None = Query(None, max_length=40), limit: int = Query(100, ge=1, le=500), _: User = Depends(require("admin", "data")), db: Session = Depends(get_db)):
    q = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    return list(db.scalars(q.where(AuditEvent.action == action) if action else q))


# ---------------------------------------------------------------------- saved views (private to the owner)
@router.get("/views", response_model=list[SavedViewOut], summary="Your saved filters and scenarios")
def views(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(SavedView).where(SavedView.user_id == user.id).order_by(SavedView.name)))


@router.post("/views", response_model=SavedViewOut, status_code=201, summary="Save a filter combination or scenario")
def save_view(body: SavedViewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if db.scalar(select(SavedView.id).where(SavedView.user_id == user.id, SavedView.kind == body.kind, SavedView.name == body.name)):
        raise ConflictError("You already have a saved item with this name.")
    view = SavedView(user_id=user.id, kind=body.kind, name=body.name, payload=body.payload)
    db.add(view)
    db.commit()
    return view


@router.delete("/views/{view_id}", status_code=204, summary="Delete a saved item")
def delete_view(view_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    view = db.get(SavedView, view_id)
    if view is None or view.user_id != user.id:
        raise NotFoundError("Saved item not found")
    db.delete(view)
    db.commit()


# ---------------------------------------------------------------------- report schedules
def _schedule(s: ReportSchedule) -> ScheduleOut:
    out = ScheduleOut.model_validate(s)
    out.next_run_at = next_run(s) if s.enabled else None
    return out


@router.get("/schedules", response_model=list[ScheduleOut], summary="Your weekly report schedules")
def schedules(user: User = Depends(require("reports")), db: Session = Depends(get_db)):
    return [_schedule(s) for s in db.scalars(select(ReportSchedule).where(ReportSchedule.user_id == user.id).order_by(ReportSchedule.id))]


@router.post("/schedules", response_model=ScheduleOut, status_code=201, summary="Schedule a weekly report")
def create_schedule(body: ScheduleIn, user: User = Depends(require("reports")), db: Session = Depends(get_db)):
    s = ReportSchedule(user_id=user.id, **body.model_dump(), created_at=datetime.now().astimezone())
    db.add(s)
    db.commit()
    audit_service.record("schedule_create", user, detail=body.model_dump())
    return _schedule(s)


@router.delete("/schedules/{schedule_id}", status_code=204, summary="Delete a schedule")
def delete_schedule(schedule_id: int, user: User = Depends(require("reports")), db: Session = Depends(get_db)) -> None:
    s = db.get(ReportSchedule, schedule_id)
    if s is None or s.user_id != user.id:
        raise NotFoundError("Schedule not found")
    db.delete(s)
    db.commit()
