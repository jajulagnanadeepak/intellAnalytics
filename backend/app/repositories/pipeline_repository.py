"""Data access for pipeline runs, file ingestions and data-quality results."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import DataQualityIssue, DataQualityMetric, FileIngestion, IngestionErrorLog, PipelineRun
from app.pipelines.ingestion import IngestionReport
from app.pipelines.quality import IssueResult


class PipelineRepository:
    """All reads and writes of pipeline metadata go through this class."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------ runs
    def create_run(self, run_uuid: str, version: str, trigger: str, force: bool) -> PipelineRun:
        run = PipelineRun(run_uuid=run_uuid, pipeline_version=version, trigger=trigger, force=force, status="RUNNING",
                          started_at=datetime.now(UTC), stages={})
        self.session.add(run)
        self.session.flush()
        return run

    def finish_run(self, run: PipelineRun, status: str, error: str | None = None, score: float | None = None) -> None:
        run.status = status
        run.finished_at = datetime.now(UTC)
        started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=UTC)
        run.duration_seconds = round((run.finished_at - started).total_seconds(), 3)
        run.error_message = error
        run.data_quality_score = score
        self.session.flush()

    def set_stage(self, run: PipelineRun, stage: str, payload: dict) -> None:
        run.stages = {**(run.stages or {}), stage: payload}
        self.session.flush()

    def list_runs(self, limit: int = 50) -> list[PipelineRun]:
        return list(self.session.scalars(select(PipelineRun).order_by(PipelineRun.id.desc()).limit(limit)))

    def latest_successful_run(self) -> PipelineRun | None:
        stmt = (
            select(PipelineRun)
            .where(PipelineRun.status == "SUCCESS")
            .order_by(PipelineRun.id.desc())
            .options(selectinload(PipelineRun.files), selectinload(PipelineRun.issues), selectinload(PipelineRun.metrics))
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def active_run(self, stale_minutes: int) -> PipelineRun | None:
        """The run in progress, if any. Runs that never finished (crash, restart) are closed as FAILED."""
        now, active = datetime.now(UTC), None
        for run in self.session.scalars(select(PipelineRun).where(PipelineRun.status == "RUNNING")):
            started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=UTC)
            if now - started > timedelta(minutes=stale_minutes):
                self.finish_run(run, "FAILED", error="Interrupted: the process ended before the run finished")
            else:
                active = run
        return active

    # ------------------------------------------------------------------ files
    def find_successful_ingestion(self, sha256: str, dataset: str) -> FileIngestion | None:
        stmt = (
            select(FileIngestion)
            .where(FileIngestion.sha256 == sha256, FileIngestion.dataset == dataset, FileIngestion.status == "SUCCESS")
            .order_by(FileIngestion.id.desc())
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def record_file(self, run: PipelineRun, report: IngestionReport) -> FileIngestion:
        row = FileIngestion(
            run_id=run.id, dataset=report.dataset, file_name=report.file_name, file_path=report.file_path,
            file_format=report.file_format, file_size_bytes=report.file_size_bytes, sha256=report.sha256,
            status=report.status, row_count=report.row_count, column_count=report.column_count,
            batch_count=report.batch_count, error_count=report.error_count,
            discovered_schema=report.discovered_schema,
            schema_drift={**report.schema_drift, "error_counts_by_type": report.error_counts_by_type},
            staging_path=report.staging_path, ingested_at=report.started_at, finished_at=report.finished_at,
            message=report.message,
        )
        for e in report.errors:
            row.errors.append(IngestionErrorLog(
                batch_number=e.batch_number, source_row_number=e.source_row_number, column_name=e.column_name,
                error_type=e.error_type, raw_value=e.raw_value, message=e.message, severity=e.severity))
        self.session.add(row)
        self.session.flush()
        return row

    # ------------------------------------------------------------------ data quality
    def save_issues(self, run: PipelineRun, issues: list[IssueResult]) -> None:
        for i in issues:
            self.session.add(DataQualityIssue(run_id=run.id, **i.to_dict()))
        self.session.flush()

    def save_metrics(self, run: PipelineRun, metrics: dict[str, dict]) -> None:
        for name, payload in metrics.items():
            self.session.add(DataQualityMetric(run_id=run.id, metric_name=name, payload=payload))
        self.session.flush()
