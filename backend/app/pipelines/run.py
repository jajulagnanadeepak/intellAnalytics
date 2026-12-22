"""End-to-end pipeline orchestrator: acquire -> ingest (staging) -> clean -> model (dbt) -> persist results.

Usage::

    python -m app.pipelines.run            # idempotent run (unchanged files are skipped at ingestion)
    python -m app.pipelines.run --force    # re-ingest every file
    python -m app.pipelines.run --skip-dbt # stop after the cleaned layer
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path

import pandas as pd

from app.core.config import Settings, get_settings
from app.core.database import session_scope
from app.core.exceptions import ConflictError
from app.core.logging import configure_logging, get_logger
from app.core.memory import release_memory
from app.models import PipelineRun
from app.pipelines.acquisition import acquire_dataset, sha256_file
from app.pipelines.cleaning import clean_all
from app.pipelines.contracts import CONTRACTS
from app.pipelines.ingestion import IngestionReport, ingest_file
from app.pipelines.modeling import run_dbt_build
from app.repositories.pipeline_repository import PipelineRepository

PIPELINE_VERSION = "1.0.0"
log = get_logger(__name__)


def _write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def _staged_is_current(path: Path, sha256: str) -> bool:
    """True when the staging parquet exists and was produced from a file with this checksum."""
    if not path.exists():
        return False
    try:
        col = pd.read_parquet(path, columns=["_file_sha256"])["_file_sha256"]
        return len(col) > 0 and (col == sha256).all()
    except Exception:
        return False


def run_pipeline(settings: Settings | None = None, *, force: bool = False, trigger: str = "cli", skip_dbt: bool = False) -> dict:
    """Execute the whole pipeline and persist its metadata. Returns a summary dict."""
    settings = settings or get_settings()
    run_uuid = str(uuid.uuid4())
    t_start = time.perf_counter()
    with session_scope() as session:
        repo = PipelineRepository(session)
        active = repo.active_run(settings.pipeline_stale_minutes)
        if active is not None:
            raise ConflictError(f"Pipeline run {active.id} is still in progress.", details={"run_id": active.id})
        run = repo.create_run(run_uuid, PIPELINE_VERSION, trigger, force)
        run_pk = run.id
    summary: dict = {"run_uuid": run_uuid, "run_id": run_pk}
    try:
        # 1. acquisition (raw layer)
        t = time.perf_counter()
        acq = acquire_dataset(settings)
        _stage(run_pk, "acquire", {"status": "SUCCESS", "seconds": round(time.perf_counter() - t, 2), "source": acq.source, "files": len(acq.files), "zip_sha256": acq.zip_sha256})

        # 2. ingestion (staging layer), idempotent per file checksum
        t = time.perf_counter()
        staged: dict[str, pd.DataFrame] = {}
        file_summ = {}
        for name, contract in CONTRACTS.items():
            src = settings.raw_dataset_dir / contract.file_name
            sha = sha256_file(src)
            staging_path = settings.staging_dir / f"{name}.parquet"
            with session_scope() as session:
                repo = PipelineRepository(session)
                prior = repo.find_successful_ingestion(sha, name)
                if prior and not force and _staged_is_current(staging_path, sha):
                    report = IngestionReport(dataset=name, file_name=src.name, file_path=str(src), file_format=contract.file_format,
                                             file_size_bytes=src.stat().st_size, sha256=sha, status="SKIPPED", row_count=prior.row_count or 0,
                                             column_count=prior.column_count or 0, batch_count=0, discovered_schema=prior.discovered_schema or {},
                                             schema_drift=prior.schema_drift or {}, staging_path=str(staging_path),
                                             message=f"unchanged since file_ingestions.id={prior.id}; staging reused")
                    report.finished_at = report.started_at
                else:
                    try:
                        report = ingest_file(contract, src, settings.staging_dir, run_uuid, settings.ingest_batch_size, settings.max_logged_errors_per_file)
                    except Exception as exc:
                        failed = IngestionReport(dataset=name, file_name=src.name, file_path=str(src), file_format=contract.file_format,
                                                 file_size_bytes=src.stat().st_size, sha256=sha, status="FAILED", message=str(exc))
                        repo.record_file(session.get(PipelineRun, run_pk), failed)
                        raise
                repo.record_file(session.get(PipelineRun, run_pk), report)
            staged[name] = pd.read_parquet(staging_path)
            file_summ[name] = {"status": report.status, "rows": report.row_count, "type_errors": report.error_count}
        _stage(run_pk, "ingest", {"status": "SUCCESS", "seconds": round(time.perf_counter() - t, 2), "files": file_summ})

        # 3. cleaning (cleaned + quarantine layers)
        t = time.perf_counter()
        result = clean_all(staged, settings.launch_ts_ist, settings.night_start_hour_ist, settings.night_end_hour_ist)
        for name, df in result.tables.items():
            _write_parquet_atomic(df, settings.cleaned_dir / f"{name}.parquet")
        for name, df in result.quarantine.items():
            _write_parquet_atomic(df, settings.quarantine_dir / f"{name}.parquet")
        _stage(run_pk, "clean", {"status": "SUCCESS", "seconds": round(time.perf_counter() - t, 2), "row_counts": result.metrics["row_counts"]})
        # The cleaned tables are on disk now; dbt reads them from there. Release them before dbt starts, so the two memory peaks
        # do not add up (measured: 1.35 GB held here while dbt needed another 0.57 GB). Issues and metrics are kept for step 5.
        staged.clear()
        result.tables.clear()
        result.quarantine.clear()
        release_memory()

        # 4. modelling (processed layer: DuckDB star schema via dbt)
        dbt_summary: dict = {"skipped": True}
        if not skip_dbt:
            t = time.perf_counter()
            dbt_summary = run_dbt_build(settings)
            _stage(run_pk, "model", {"status": "SUCCESS", "seconds": round(time.perf_counter() - t, 2), **{k: v for k, v in dbt_summary.items() if k != "failed"}})

        # 5. persist data-quality results
        score = result.metrics["quality_score"]["cleaned"]["score"]
        result.metrics["dbt"] = dbt_summary
        with session_scope() as session:
            repo = PipelineRepository(session)
            run = session.get(PipelineRun, run_pk)
            repo.save_issues(run, result.issues)
            repo.save_metrics(run, result.metrics)
            repo.finish_run(run, "SUCCESS", score=score)
        snapshot = {"run_uuid": run_uuid, "issues": [i.to_dict() for i in result.issues], "metrics": result.metrics}
        (settings.processed_dir).mkdir(parents=True, exist_ok=True)
        (settings.processed_dir / "dq_results.json").write_text(json.dumps(snapshot, indent=2, default=str))
        summary.update(status="SUCCESS", seconds=round(time.perf_counter() - t_start, 2), row_counts=result.metrics["row_counts"],
                       quality_score=result.metrics["quality_score"], dbt=dbt_summary)
        log.info("pipeline finished", extra={"run_uuid": run_uuid, "seconds": summary["seconds"]})
        return summary
    except Exception as exc:
        with session_scope() as session:
            run = session.get(PipelineRun, run_pk)
            PipelineRepository(session).finish_run(run, "FAILED", error=f"{type(exc).__name__}: {exc}")
        log.exception("pipeline failed", extra={"run_uuid": run_uuid})
        raise


def _stage(run_pk: int, stage: str, payload: dict) -> None:
    with session_scope() as session:
        run = session.get(PipelineRun, run_pk)
        PipelineRepository(session).set_stage(run, stage, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Night Owl data pipeline")
    parser.add_argument("--force", action="store_true", help="re-ingest files even if unchanged")
    parser.add_argument("--skip-dbt", action="store_true", help="stop after the cleaned layer")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    summary = run_pipeline(settings, force=args.force, skip_dbt=args.skip_dbt)
    print(json.dumps({k: summary[k] for k in ("run_uuid", "status", "seconds", "row_counts", "quality_score")}, indent=2, default=str))


if __name__ == "__main__":
    main()
