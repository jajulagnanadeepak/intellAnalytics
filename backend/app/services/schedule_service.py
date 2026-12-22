"""Weekly report schedules. A scheduler (cron, GitHub Actions, Render cron job) calls ``python -m app.cli run-schedules`` every hour."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.warehouse import AnalyticsWarehouse
from app.core.config import IST, Settings
from app.core.logging import get_logger
from app.core.security import areas_of
from app.models import ReportSchedule, User
from app.services import audit_service
from app.services.data_quality_service import DataQualityService
from app.services.reporting_service import ReportingService, to_csv, to_pdf

log = get_logger(__name__)


def last_due(s: ReportSchedule, now: datetime) -> datetime:
    """The most recent time the schedule should have run."""
    local = now.astimezone(IST)
    due = (local - timedelta(days=(local.weekday() - s.weekday) % 7)).replace(hour=s.hour_ist, minute=0, second=0, microsecond=0)
    return due if due <= local else due - timedelta(days=7)


def next_run(s: ReportSchedule, now: datetime | None = None) -> datetime:
    return last_due(s, now or datetime.now(UTC)) + timedelta(days=7)


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def is_due(s: ReportSchedule, now: datetime) -> bool:
    """Due once per week. A missed hour is caught up at the next call; a new schedule waits for its first slot."""
    return s.enabled and _aware(s.last_run_at or s.created_at) < last_due(s, now)


def run_due(session: Session, settings: Settings, now: datetime | None = None) -> list[Path]:
    """Write every due report to data/reports. One failing report does not stop the others."""
    now = now or datetime.now(UTC)
    written: list[Path] = []
    for s in session.scalars(select(ReportSchedule).where(ReportSchedule.enabled)):
        owner = session.get(User, s.user_id)
        if not is_due(s, now) or owner is None or not owner.is_active or "reports" not in areas_of(owner.role):
            continue
        try:
            dq = DataQualityService(session, settings)
            report = ReportingService(AnalyticsWarehouse(settings), dq.issues, dq.score).build(s.report_key)
            settings.reports_dir.mkdir(parents=True, exist_ok=True)
            path = settings.reports_dir / f"{now.astimezone(IST):%Y-%m-%d}_{s.report_key}_{s.id}.{s.file_format}"
            path.write_bytes(to_pdf(report) if s.file_format == "pdf" else to_csv(report))
        except Exception:
            log.exception("scheduled report failed", extra={"schedule_id": s.id})
            audit_service.record("scheduled_report", owner, status="failed", detail={"report": s.report_key})
            continue
        s.last_run_at, s.last_file = now, path.name
        session.commit()
        audit_service.record("scheduled_report", owner, detail={"report": s.report_key, "file": path.name})
        written.append(path)
    return written
