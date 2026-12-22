"""Passwords, session tokens, roles and permissions."""
from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.logging import get_logger

log = get_logger(__name__)
_hasher = PasswordHasher()
ALGORITHM = "HS256"
COOKIE_NAME = "zippto_session"
MIN_PASSWORD_LENGTH = 12

# Areas of the application. Every endpoint outside /health and /auth names the area it belongs to.
AREAS = ("overview", "finance", "experiment", "customers", "forecast", "data", "reports", "assistant", "admin")
ROLES: dict[str, dict] = {
    "cfo": {"label": "CFO", "areas": {"overview", "finance", "experiment", "forecast", "reports", "assistant"}},
    "growth_manager": {"label": "Growth Manager", "areas": {"overview", "experiment", "customers", "forecast", "assistant"}},
    "operations_manager": {"label": "Operations Manager", "areas": {"overview", "finance", "forecast", "assistant"}},
    "data_analyst": {"label": "Data Analyst", "areas": {"overview", "finance", "experiment", "customers", "forecast", "data", "reports", "assistant"}},
    "admin": {"label": "Administrator", "areas": set(AREAS)},
    # Self-registered accounts: the executive overview only, until an administrator grants a role.
    "viewer": {"label": "Viewer", "areas": {"overview"}},
}
SELF_SERVICE_ROLE = "viewer"


def areas_of(role: str) -> set[str]:
    return ROLES.get(role, {"areas": set()})["areas"]


def hash_password(password: str) -> str:
    return _hasher.hash(password)


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


def verify_password(password: str, stored: str | None) -> bool:
    """Check a password. An unknown user costs the same time as a wrong password, so accounts cannot be probed."""
    try:
        return _hasher.verify(stored or _dummy_hash(), password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


@lru_cache
def _development_key() -> str:
    log.warning("SECRET_KEY is not set; using a temporary key, so sessions end when the server restarts")
    return secrets.token_urlsafe(48)


def signing_key(settings: Settings) -> str:
    if settings.secret_key:
        if settings.is_production and len(settings.secret_key) < 32:
            raise RuntimeError("SECRET_KEY must have at least 32 characters in production")
        return settings.secret_key
    if settings.is_production:
        raise RuntimeError("SECRET_KEY must be set in production")
    return _development_key()


def create_token(settings: Settings, user_id: int, token_version: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode({"sub": str(user_id), "ver": token_version, "iat": now, "exp": now + timedelta(hours=settings.session_hours)},
                      signing_key(settings), algorithm=ALGORITHM)


def read_token(settings: Settings, token: str) -> tuple[int, int]:
    """Return (user id, token version) or raise."""
    try:
        claims = jwt.decode(token, signing_key(settings), algorithms=[ALGORITHM], options={"require": ["sub", "ver", "exp"]})
        return int(claims["sub"]), int(claims["ver"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise AuthenticationError("Your session has ended. Sign in again.") from exc
