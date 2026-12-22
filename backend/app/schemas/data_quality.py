"""Pydantic response models for the data-quality and pipeline API."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

# Stored in UTC. SQLite drops the zone, so it is put back; clients then always receive an unambiguous time.
UtcDateTime = Annotated[datetime, AfterValidator(lambda v: v if v.tzinfo else v.replace(tzinfo=UTC))]


class RunRef(BaseModel):
    """Which pipeline run a response was computed from."""

    run_id: int
    run_uuid: str
    finished_at: UtcDateTime | None


class HealthResponse(BaseModel):
    status: str
    app: str
    environment: str
    version: str


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, Any]


class FileInventoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dataset: str
    file_name: str
    file_format: str
    file_size_bytes: int
    sha256: str
    status: str
    row_count: int | None
    column_count: int | None
    batch_count: int | None
    error_count: int
    staging_path: str | None
    ingested_at: UtcDateTime | None
    message: str | None


class InventoryResponse(BaseModel):
    run: RunRef
    dataset_name: str
    raw_dir: str
    files: list[FileInventoryItem]
    document_files: list[str]
    schemas: dict[str, dict[str, Any]] = Field(description="Discovered schema per dataset")


class CountsResponse(BaseModel):
    run: RunRef
    layer: str
    counts: dict[str, Any]


class MetricResponse(BaseModel):
    run: RunRef
    metric: str
    data: dict[str, Any]


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    issue_number: int
    issue_key: str
    title: str
    dataset: str
    original_row_count: int
    affected_records: int
    detection_method: str
    cleaning_rule: str
    action: str
    records_fixed: int
    records_removed: int
    remaining_records: int
    validation_passed: bool
    validation_detail: str
    details: dict[str, Any]


class IssuesResponse(BaseModel):
    run: RunRef
    issues: list[IssueOut]


class ScoreResponse(BaseModel):
    run: RunRef
    raw: dict[str, float]
    cleaned: dict[str, float]
    checks_passed: int
    checks_total: int
    definition: str


class PipelineRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_uuid: str
    pipeline_version: str
    status: str
    trigger: str
    force: bool
    started_at: UtcDateTime | None
    finished_at: UtcDateTime | None
    duration_seconds: float | None
    stages: dict[str, Any] | None
    error_message: str | None
    data_quality_score: float | None


class PipelineRunsResponse(BaseModel):
    runs: list[PipelineRunOut]


class FileRunOut(FileInventoryItem):
    seconds: float | None
    error_counts: dict[str, int]


class RejectedValue(BaseModel):
    dataset: str
    source_row_number: int | None
    column_name: str | None
    error_type: str
    raw_value: str | None
    message: str


class PipelineRunDetail(BaseModel):
    run: PipelineRunOut
    files: list[FileRunOut]
    rejected_values: list[RejectedValue] = Field(description="Sample of values that failed type validation")
    row_counts: dict[str, Any] | None
    dbt: dict[str, Any] | None


class TriggerResponse(BaseModel):
    accepted: bool
    message: str
