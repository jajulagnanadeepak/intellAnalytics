"""FastAPI dependencies: services, the signed-in user, and access checks."""
from __future__ import annotations

from collections.abc import Callable, Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.analytics.warehouse import AnalyticsWarehouse
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import COOKIE_NAME, areas_of, read_token
from app.models import User
from app.services.data_quality_service import DataQualityService
from app.services.reporting_service import ReportingService

CSRF_HEADER = "x-requested-with"


def get_dq_service(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> Iterator[DataQualityService]:
    yield DataQualityService(db, settings)


def get_warehouse(settings: Settings = Depends(get_settings)) -> AnalyticsWarehouse:
    return AnalyticsWarehouse(settings)


def get_reporting(w: AnalyticsWarehouse = Depends(get_warehouse), dq: DataQualityService = Depends(get_dq_service)) -> ReportingService:
    return ReportingService(w, dq.issues, dq.score)


def current_user(request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> User:
    """The signed-in user, from the session cookie (browser) or a bearer token (API clients)."""
    scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and bearer:
        token = bearer
    else:
        token = request.cookies.get(COOKIE_NAME)
        # Browsers attach cookies to cross-site requests; they cannot attach a custom header without CORS approval.
        if token and request.method not in ("GET", "HEAD", "OPTIONS") and CSRF_HEADER not in request.headers:
            raise PermissionDeniedError("Request blocked: missing X-Requested-With header.")
    if not token:
        raise AuthenticationError("Sign in to continue.")
    user_id, version = read_token(settings, token)
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != version:
        raise AuthenticationError("Your session has ended. Sign in again.")
    return user


def require(*areas: str) -> Callable[..., User]:
    """Dependency that lets a user in when their role covers at least one of the areas."""

    def check(user: User = Depends(current_user)) -> User:
        if not areas_of(user.role) & set(areas):
            raise PermissionDeniedError("Your role does not include this area.", details={"needs_one_of": list(areas)})
        return user

    check.areas = areas  # type: ignore[attr-defined]  # read by the test that every route is protected
    return check


def has_finance(user: User) -> bool:
    return "finance" in areas_of(user.role)
