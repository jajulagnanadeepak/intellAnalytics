"""Accounts and sign-in."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ConflictError, NotFoundError, TooManyAttemptsError
from app.core.security import hash_password, verify_password
from app.models import User
from app.services import audit_service


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value  # SQLite drops the zone


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session, self.settings = session, settings

    def by_email(self, email: str) -> User | None:
        return self.session.scalar(select(User).where(User.email == email.strip().lower()))

    def sign_in(self, email: str, password: str) -> User:
        """Check credentials. Repeated failures lock the account for a while."""
        user, now = self.by_email(email), datetime.now(UTC)
        if user and (until := _utc(user.locked_until)) and until > now:
            audit_service.record("login", user, status="blocked")
            raise TooManyAttemptsError(f"Too many failed attempts. Try again in {int((until - now).total_seconds() // 60) + 1} minutes.")
        if not verify_password(password, user.password_hash if user else None) or not user or not user.is_active:
            if user:
                user.failed_logins += 1
                if user.failed_logins >= self.settings.login_max_failures:
                    user.failed_logins, user.locked_until = 0, now + timedelta(minutes=self.settings.login_lockout_minutes)
                self.session.commit()
            audit_service.record("login", user, status="failed", email=email.strip().lower()[:254])
            raise AuthenticationError("Email or password is incorrect.")
        user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
        self.session.commit()
        audit_service.record("login", user)
        return user

    def create(self, email: str, full_name: str, role: str, password: str) -> User:
        if self.by_email(email):
            raise ConflictError("An account with this email already exists.")
        user = User(email=email.strip().lower(), full_name=full_name.strip(), role=role, password_hash=hash_password(password), is_active=True,
                    token_version=1, failed_logins=0)
        self.session.add(user)
        self.session.commit()
        return user

    def set_password(self, user: User, password: str) -> None:
        """Change the password and end every existing session."""
        user.password_hash = hash_password(password)
        user.token_version += 1
        user.failed_logins, user.locked_until = 0, None
        self.session.commit()

    def change_password(self, user: User, current: str, new: str) -> None:
        if not verify_password(current, user.password_hash):
            raise AuthenticationError("The current password is incorrect.")
        self.set_password(user, new)

    def update(self, user_id: int, *, role: str | None, is_active: bool | None, acting: User) -> User:
        user = self.session.get(User, user_id)
        if user is None:
            raise NotFoundError("Account not found")
        if user.id == acting.id and (is_active is False or (role and role != user.role)):
            raise ConflictError("You cannot remove your own administrator access.")
        if role:
            user.role = role
        if is_active is not None:
            user.is_active = is_active
        self.session.commit()
        return user

    def list_users(self) -> list[User]:
        return list(self.session.scalars(select(User).order_by(User.email)))


def ensure_dev_admin(settings: Settings) -> str:
    """Create the first administrator from DEV_ADMIN_EMAIL and DEV_ADMIN_PASSWORD.

    Runs only in development, only when both are set, and only while the database has no accounts at all,
    so it can never overwrite or add to real accounts. Returns what happened, for the log; never the password.
    """
    from sqlalchemy import func

    from app.core.database import session_scope
    from app.core.security import MIN_PASSWORD_LENGTH

    if settings.environment.lower() != "development":
        return "skipped: not development"
    if not (settings.dev_admin_email and settings.dev_admin_password):
        return "skipped: DEV_ADMIN_EMAIL or DEV_ADMIN_PASSWORD not set"
    if len(settings.dev_admin_password) < MIN_PASSWORD_LENGTH:
        return f"skipped: DEV_ADMIN_PASSWORD needs at least {MIN_PASSWORD_LENGTH} characters"
    with session_scope() as s:
        if s.scalar(select(func.count()).select_from(User)):
            return "skipped: accounts already exist"
        AuthService(s, settings).create(settings.dev_admin_email, settings.dev_admin_name, "admin", settings.dev_admin_password)
    return f"created administrator {settings.dev_admin_email.strip().lower()}"
