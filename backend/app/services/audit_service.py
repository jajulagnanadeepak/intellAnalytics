"""Audit trail. Written in its own transaction, so an event survives when the request itself fails."""
from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.core.database import session_scope
from app.core.logging import get_logger
from app.models import AuditEvent, User

log = get_logger(__name__)


def record(action: str, user: User | None = None, *, status: str = "ok", detail: dict[str, Any] | None = None,
           duration_ms: float | None = None, email: str | None = None) -> None:
    """Store one event. A logging failure is reported but never breaks the user's request."""
    try:
        with session_scope() as s:
            s.add(AuditEvent(user_id=user.id if user else None, user_email=user.email if user else email, action=action, status=status,
                             duration_ms=duration_ms, detail=detail or {}))
    except Exception:
        log.exception("could not write audit event", extra={"action": action})


@contextmanager
def audited(action: str, user: User, detail: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Time a block and record its outcome. The block may add to the yielded detail."""
    start, status = time.perf_counter(), "ok"
    try:
        yield detail
    except Exception as exc:
        status = "failed"
        detail["error"] = str(exc)[:500]
        raise
    finally:
        record(action, user, status=status, detail=detail, duration_ms=round((time.perf_counter() - start) * 1000, 1))
