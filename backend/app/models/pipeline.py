"""Pipeline execution, file metadata and data-quality result tables."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PipelineRun(Base):
    """One execution of the end-to-end pipeline (ingest -> clean -> model)."""

    __tablename__ = "pipeline_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_uuid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING")  # RUNNING/SUCCESS/FAILED
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, default="cli")
    force: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    stages: Mapped[dict] = mapped_column(JSON, default=dict)  # stage -> {status, seconds, rows}
    error_message: Mapped[str | None] = mapped_column(Text)
    data_quality_score: Mapped[float | None] = mapped_column(Float)

    files: Mapped[list[FileIngestion]] = relationship(back_populates="run", cascade="all, delete-orphan")
    issues: Mapped[list[DataQualityIssue]] = relationship(back_populates="run", cascade="all, delete-orphan")
    metrics: Mapped[list[DataQualityMetric]] = relationship(back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_pipeline_runs_status_started", "status", "started_at"),)


class FileIngestion(Base):
    """File-level metadata and processing status for one source file in one run."""

    __tablename__ = "file_ingestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=False)
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # PENDING/RUNNING/SUCCESS/FAILED/SKIPPED
    row_count: Mapped[int | None] = mapped_column(BigInteger)
    column_count: Mapped[int | None] = mapped_column(Integer)
    batch_count: Mapped[int | None] = mapped_column(Integer)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    discovered_schema: Mapped[dict | None] = mapped_column(JSON)
    schema_drift: Mapped[dict | None] = mapped_column(JSON)
    staging_path: Mapped[str | None] = mapped_column(Text)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str | None] = mapped_column(Text)

    run: Mapped[PipelineRun] = relationship(back_populates="files")
    errors: Mapped[list[IngestionErrorLog]] = relationship(back_populates="file", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_file_ingestions_sha_status", "sha256", "status"),
        Index("ix_file_ingestions_dataset", "dataset"),
    )


class IngestionErrorLog(Base):
    """Row- or column-level validation errors found while ingesting a file (sampled)."""

    __tablename__ = "ingestion_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_ingestion_id: Mapped[int] = mapped_column(ForeignKey("file_ingestions.id", ondelete="CASCADE"), nullable=False)
    batch_number: Mapped[int | None] = mapped_column(Integer)
    source_row_number: Mapped[int | None] = mapped_column(BigInteger)
    column_name: Mapped[str | None] = mapped_column(String(128))
    error_type: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="ERROR")
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    file: Mapped[FileIngestion] = relationship(back_populates="errors")


class DataQualityIssue(Base):
    """Audit record for one data-quality issue investigated in one run."""

    __tablename__ = "dq_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=False)
    issue_key: Mapped[str] = mapped_column(String(64), nullable=False)
    issue_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    original_row_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    affected_records: Mapped[int] = mapped_column(BigInteger, nullable=False)
    detection_method: Mapped[str] = mapped_column(Text, nullable=False)
    cleaning_rule: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)  # removed / fixed / split / flagged / none
    records_fixed: Mapped[int] = mapped_column(BigInteger, default=0)
    records_removed: Mapped[int] = mapped_column(BigInteger, default=0)
    remaining_records: Mapped[int] = mapped_column(BigInteger, nullable=False)
    validation_passed: Mapped[bool] = mapped_column(nullable=False)
    validation_detail: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict)

    run: Mapped[PipelineRun] = relationship(back_populates="issues")

    __table_args__ = (Index("ix_dq_issues_run_key", "run_id", "issue_key", unique=True),)


class DataQualityMetric(Base):
    """Named JSON metric snapshot (e.g. city_normalization, missing_values) per run."""

    __tablename__ = "dq_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)

    run: Mapped[PipelineRun] = relationship(back_populates="metrics")

    __table_args__ = (Index("ix_dq_metrics_run_name", "run_id", "metric_name", unique=True),)
