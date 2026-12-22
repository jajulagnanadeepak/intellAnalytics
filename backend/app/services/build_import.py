"""Bring the pipeline run of the image build into the runtime database.

The image build runs the full pipeline (``python -m app.cli prebuild``) with a throwaway SQLite database, because no
production database is reachable while an image is built. The warehouse it produces ships in the image; the record of
that run (files, checksums, data-quality issues and metrics) would otherwise be lost, and the Data Quality and Pipeline
pages would be empty. At start, this copies that one run into the real database:

* once: a run whose ``run_uuid`` already exists is skipped, so restarts and parallel starts add nothing twice
  (``run_uuid`` is unique, so a race ends in a rolled-back duplicate, not a second copy);
* whole or not at all: one transaction;
* only metadata of that run, never accounts, audit events or anything else.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

BUILD_DB_NAME = "build_metadata.db"


def build_db_path(data_dir: Path) -> Path:
    return Path(data_dir) / BUILD_DB_NAME


def _copy(src: Connection, dst: Connection, table, where, remap: dict[str, dict[int, int]]) -> dict[int, int]:
    """Copy matching rows without their ids; return old id -> new id."""
    ids: dict[int, int] = {}
    for row in src.execute(select(table).where(where)).mappings():
        values = {k: v for k, v in row.items() if k != "id"}
        for column, mapping in remap.items():
            values[column] = mapping[values[column]]
        ids[row["id"]] = dst.execute(table.insert().values(**values)).inserted_primary_key[0]
    return ids


def import_build_run(data_dir: Path, target: Engine) -> str:
    """Copy the build's successful pipeline run into ``target``. Returns what happened, for the log."""
    from app.models.pipeline import DataQualityIssue, DataQualityMetric, FileIngestion, IngestionErrorLog, PipelineRun

    path = build_db_path(data_dir)
    if not path.exists():
        return "skipped: no build metadata in this image"
    source = create_engine(f"sqlite:///{path}")
    try:
        with source.connect() as src:
            runs = PipelineRun.__table__
            run = src.execute(select(runs).where(runs.c.status == "SUCCESS").order_by(runs.c.id.desc()).limit(1)).mappings().first()
            if run is None:
                return "skipped: the build has no successful pipeline run"
            with target.connect() as probe:
                if probe.execute(select(runs.c.id).where(runs.c.run_uuid == run["run_uuid"])).first():
                    return f"skipped: build run {run['run_uuid']} is already recorded"
            try:
                with target.begin() as dst:
                    run_ids = _copy(src, dst, runs, runs.c.id == run["id"], {})
                    files = FileIngestion.__table__
                    file_ids = _copy(src, dst, files, files.c.run_id == run["id"], {"run_id": run_ids})
                    if file_ids:
                        errors = IngestionErrorLog.__table__
                        _copy(src, dst, errors, errors.c.file_ingestion_id.in_(list(file_ids)), {"file_ingestion_id": file_ids})
                    for model in (DataQualityIssue, DataQualityMetric):
                        t = model.__table__
                        _copy(src, dst, t, t.c.run_id == run["id"], {"run_id": run_ids})
            except IntegrityError:
                return f"skipped: build run {run['run_uuid']} was recorded by another process meanwhile"
            return f"imported build run {run['run_uuid']} ({len(file_ids)} files)"
    finally:
        source.dispose()
