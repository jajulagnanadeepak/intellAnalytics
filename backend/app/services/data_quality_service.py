"""Business logic behind the data-quality API: reads persisted run results and the DuckDB warehouse."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.analytics.warehouse import WarehouseQueries
from app.core.config import Settings
from app.core.exceptions import DataNotReadyError, NotFoundError
from app.models import PipelineRun
from app.pipelines.contracts import DOCUMENT_FILES
from app.repositories.pipeline_repository import PipelineRepository
from app.schemas.data_quality import FileInventoryItem, IssueOut, RunRef


class DataQualityService:
    """Assemble data-quality views from the latest successful pipeline run."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self.repo = PipelineRepository(session)
        self.settings = settings

    # ------------------------------------------------------------------ helpers
    def latest_run(self) -> PipelineRun:
        run = self.repo.latest_successful_run()
        if run is None:
            raise DataNotReadyError("No successful pipeline run yet. Run `python -m app.pipelines.run` first.")
        return run

    @staticmethod
    def run_ref(run: PipelineRun) -> RunRef:
        return RunRef(run_id=run.id, run_uuid=run.run_uuid, finished_at=run.finished_at)

    def metric(self, name: str, run: PipelineRun | None = None) -> tuple[PipelineRun, dict[str, Any]]:
        run = run or self.latest_run()
        for m in run.metrics:
            if m.metric_name == name:
                return run, m.payload
        raise NotFoundError(f"Metric '{name}' not recorded for run {run.id}")

    def _issue(self, run: PipelineRun, key: str) -> dict[str, Any]:
        for i in run.issues:
            if i.issue_key == key:
                return IssueOut.model_validate(i).model_dump()
        raise NotFoundError(f"Issue '{key}' not recorded for run {run.id}")

    # ------------------------------------------------------------------ views
    def inventory(self) -> dict[str, Any]:
        run = self.latest_run()
        files = sorted(run.files, key=lambda f: f.dataset)
        return {
            "run": self.run_ref(run),
            "dataset_name": self.settings.dataset_name,
            "raw_dir": str(self.settings.raw_dataset_dir),
            "files": [FileInventoryItem.model_validate(f) for f in files],
            "document_files": [d for d in DOCUMENT_FILES if (self.settings.raw_dataset_dir / d).exists()],
            "schemas": {f.dataset: {"columns": f.discovered_schema, "drift": f.schema_drift} for f in files},
        }

    def raw_counts(self) -> dict[str, Any]:
        run = self.latest_run()
        counts = {f.dataset: {"rows": f.row_count, "columns": f.column_count, "type_errors": f.error_count, "status": f.status} for f in run.files}
        _, tz = self.metric("timezone", run)
        counts["orders_breakdown"] = {"utc_stamped_rows": tz.get("raw_utc_rows"), "ist_stamped_rows": tz.get("raw_ist_rows")}
        return {"run": self.run_ref(run), "layer": "raw", "counts": counts}

    def cleaned_counts(self) -> dict[str, Any]:
        run = self.latest_run()
        _, rc = self.metric("row_counts", run)
        counts: dict[str, Any] = {"reconciliation": rc}
        counts["warehouse"] = WarehouseQueries(self.settings.duckdb_path).table_counts()
        return {"run": self.run_ref(run), "layer": "cleaned", "counts": counts}

    def metric_view(self, metric: str, issue_key: str | None = None) -> dict[str, Any]:
        run, payload = self.metric(metric)
        data = dict(payload)
        if issue_key:
            data["issue"] = self._issue(run, issue_key)
        return {"run": self.run_ref(run), "metric": metric, "data": data}

    def issues(self) -> dict[str, Any]:
        run = self.latest_run()
        return {"run": self.run_ref(run), "issues": [IssueOut.model_validate(i) for i in sorted(run.issues, key=lambda i: i.issue_number)]}

    def issue(self, key: str) -> dict[str, Any]:
        run = self.latest_run()
        return {"run": self.run_ref(run), "issues": [self._issue(run, key)]}

    def refunds(self) -> dict[str, Any]:
        view = self.metric_view("refunds", "refund_rows")
        view["data"]["warehouse"] = WarehouseQueries(self.settings.duckdb_path).refund_validation()
        return view

    def score(self) -> dict[str, Any]:
        run, q = self.metric("quality_score")
        return {"run": self.run_ref(run), **q}

    def runs(self, limit: int) -> list[PipelineRun]:
        return self.repo.list_runs(limit)

    def run(self, run_id: int) -> PipelineRun:
        run = self.repo.session.get(PipelineRun, run_id)
        if run is None:
            raise NotFoundError(f"Pipeline run {run_id} not found")
        return run

    def run_details(self, run_id: int) -> dict[str, Any]:
        """Everything the monitoring page shows about one run."""
        run = self.run(run_id)
        metrics = {m.metric_name: m.payload for m in run.metrics}
        files = sorted(run.files, key=lambda f: f.dataset)
        return {
            "run": run,
            "files": [{**FileInventoryItem.model_validate(f).model_dump(), "error_counts": (f.schema_drift or {}).get("error_counts_by_type") or {},
                       "seconds": round((f.finished_at - f.ingested_at).total_seconds(), 2) if f.finished_at and f.ingested_at else None} for f in files],
            "rejected_values": [{"dataset": f.dataset, "source_row_number": e.source_row_number, "column_name": e.column_name, "error_type": e.error_type,
                                 "raw_value": e.raw_value, "message": e.message} for f in files for e in f.errors[:50]],
            "row_counts": metrics.get("row_counts"), "dbt": metrics.get("dbt"),
        }
