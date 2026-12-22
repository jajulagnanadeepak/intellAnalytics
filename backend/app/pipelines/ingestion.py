"""Reusable ingestion framework: raw file -> staging layer.

For every source file the ingester:

1. computes file-level metadata (size, SHA-256, format);
2. discovers the schema (column names, inferred types, null counts, samples);
3. validates columns against the dataset contract (missing / unexpected / order);
4. reads the file in batches and validates data types row by row
   (pattern, enum, numeric, boolean, date and timestamp parsing);
5. writes the untouched values (as strings) plus lineage columns
   (``_source_file``, ``_source_row_number``, ``_batch_number``, ``_run_id``,
   ``_ingested_at``, ``_file_sha256``) to ``data/staging/<dataset>.parquet``.

Staging is written atomically (temporary file then rename), so re-running the
ingestion for the same file is idempotent: the output is replaced, never appended.
Type errors are *logged*, not fixed: fixing is the cleaning layer's job.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from app.core.exceptions import SchemaValidationError
from app.core.logging import get_logger
from app.pipelines.acquisition import sha256_file
from app.pipelines.contracts import ColumnContract, DatasetContract

log = get_logger(__name__)

LINEAGE_COLUMNS = ("_source_file", "_source_row_number", "_batch_number", "_run_id", "_ingested_at", "_file_sha256")
_BOOL_VALUES = {"true", "false"}


@dataclass
class ValidationErrorRecord:
    batch_number: int | None
    source_row_number: int | None
    column_name: str | None
    error_type: str
    raw_value: str | None
    message: str
    severity: str = "ERROR"


@dataclass
class IngestionReport:
    """Everything known about one file after ingestion."""

    dataset: str
    file_name: str
    file_path: str
    file_format: str
    file_size_bytes: int
    sha256: str
    status: str = "PENDING"
    row_count: int = 0
    column_count: int = 0
    batch_count: int = 0
    error_count: int = 0
    error_counts_by_type: dict[str, int] = field(default_factory=dict)
    discovered_schema: dict = field(default_factory=dict)
    schema_drift: dict = field(default_factory=dict)
    staging_path: str | None = None
    errors: list[ValidationErrorRecord] = field(default_factory=list)
    message: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


# --------------------------------------------------------------------------- schema discovery
def _infer_type(values: pd.Series) -> str:
    v = values[values != ""]
    if v.empty:
        return "empty"
    if v.str.lower().isin(_BOOL_VALUES).all():
        return "bool"
    if pd.to_numeric(v, errors="coerce").notna().all():
        return "int" if v.str.fullmatch(r"-?\d+").all() else "float"
    if v.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
        return "date"
    if v.str.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}Z?").all():
        return "timestamp"
    return "string"


def discover_schema(df: pd.DataFrame) -> dict:
    """Profile a string-typed frame: inferred type, nulls, distinct count, samples, text formats."""
    schema: dict[str, dict] = {}
    for col in df.columns:
        s = df[col]
        shapes = s.str.replace(r"\d", "9", regex=True).value_counts().head(5)
        schema[col] = {
            "inferred_type": _infer_type(s),
            "null_or_empty": int((s == "").sum()),
            "distinct": int(s.nunique()),
            "sample_values": s[s != ""].drop_duplicates().head(5).tolist(),
            "value_shapes": {k: int(v) for k, v in shapes.items()},
        }
    return schema


def validate_columns(contract: DatasetContract, columns: list[str]) -> dict:
    """Compare discovered columns with the contract. Missing columns are fatal."""
    expected = contract.column_names
    drift = {
        "missing": [c for c in expected if c not in columns],
        "unexpected": [c for c in columns if c not in expected],
        "order_matches": [c for c in columns if c in expected] == [c for c in expected if c in columns],
    }
    if drift["missing"]:
        raise SchemaValidationError(
            f"{contract.file_name}: missing required columns {drift['missing']}", details=drift
        )
    return drift


# --------------------------------------------------------------------------- type validation
def _invalid_mask(col: ColumnContract, s: pd.Series) -> tuple[pd.Series, str]:
    """Return a boolean mask of values that violate the column contract, and the error type."""
    empty = s == ""
    if not col.nullable and col.type != "string":
        null_violation = empty
    else:
        null_violation = pd.Series(False, index=s.index)
    present = ~empty
    if col.type in ("id", "timestamp", "date") and col.pattern:
        bad = present & ~s.str.fullmatch(col.pattern).fillna(False)
        if col.type == "timestamp":
            parsed = pd.to_datetime(s.str.replace("T", " ").str.rstrip("Z"), errors="coerce", format="%Y-%m-%d %H:%M:%S")
            bad |= present & parsed.isna()
        if col.type == "date":
            bad |= present & pd.to_datetime(s, errors="coerce", format="%Y-%m-%d").isna()
        return null_violation | bad, f"invalid_{col.type}"
    if col.type == "enum" and col.allowed:
        return null_violation | (present & ~s.isin(col.allowed)), "invalid_enum"
    if col.type == "int":
        return null_violation | (present & ~s.str.fullmatch(r"-?\d+").fillna(False)), "invalid_int"
    if col.type == "float":
        return null_violation | (present & pd.to_numeric(s, errors="coerce").isna()), "invalid_float"
    if col.type == "bool":
        return null_violation | (present & ~s.str.lower().isin(_BOOL_VALUES)), "invalid_bool"
    return null_violation, "null_in_required"


def validate_batch(
    contract: DatasetContract, batch: pd.DataFrame, batch_number: int, max_errors: int, report: IngestionReport
) -> None:
    """Validate every contract column of a batch; count all errors, keep a sample."""
    counts: Counter[str] = Counter(report.error_counts_by_type)
    for col in contract.columns:
        if col.name not in batch.columns:
            continue
        mask, err_type = _invalid_mask(col, batch[col.name])
        n = int(mask.sum())
        if not n:
            continue
        counts[f"{col.name}:{err_type}"] += n
        report.error_count += n
        for idx in batch.index[mask][: max(0, max_errors - len(report.errors))]:
            report.errors.append(
                ValidationErrorRecord(
                    batch_number=batch_number,
                    source_row_number=int(batch.at[idx, "_source_row_number"]),
                    column_name=col.name,
                    error_type=err_type,
                    raw_value=str(batch.at[idx, col.name])[:500],
                    message=f"value violates contract type '{col.type}'",
                )
            )
    report.error_counts_by_type = dict(counts)


# --------------------------------------------------------------------------- readers
def _read_batches(path: Path, contract: DatasetContract, batch_size: int) -> Iterator[pd.DataFrame]:
    if contract.file_format == "csv":
        yield from pd.read_csv(path, dtype=str, keep_default_na=False, chunksize=batch_size)
    elif contract.file_format == "json":
        payload = json.loads(path.read_text())
        rows = payload if isinstance(payload, list) else [payload]
        yield pd.DataFrame(rows).astype(str)
    else:  # pragma: no cover - guarded by contract typing
        raise SchemaValidationError(f"Unsupported format {contract.file_format}")


def ingest_file(
    contract: DatasetContract,
    source_path: Path,
    staging_dir: Path,
    run_id: str,
    batch_size: int = 50_000,
    max_logged_errors: int = 200,
) -> IngestionReport:
    """Ingest one raw file into the staging layer and return its report.

    Raises SchemaValidationError when required columns are missing; all other
    problems are recorded on the report.
    """
    report = IngestionReport(
        dataset=contract.name,
        file_name=source_path.name,
        file_path=str(source_path),
        file_format=contract.file_format,
        file_size_bytes=source_path.stat().st_size,
        sha256=sha256_file(source_path),
        status="RUNNING",
    )
    ingested_at = datetime.now(UTC).isoformat()
    staging_dir.mkdir(parents=True, exist_ok=True)
    final_path = staging_dir / f"{contract.name}.parquet"
    tmp_path = staging_dir / f".{contract.name}.{run_id}.parquet.tmp"
    writer: pq.ParquetWriter | None = None
    profile_frames: list[pd.DataFrame] = []
    row_offset = 0
    try:
        for batch_number, batch in enumerate(_read_batches(source_path, contract, batch_size), start=1):
            if batch_number == 1:
                report.schema_drift = validate_columns(contract, list(batch.columns))
                report.column_count = len(batch.columns)
            batch = batch.reset_index(drop=True)
            batch["_source_row_number"] = range(row_offset + 2, row_offset + 2 + len(batch))  # +1 header, 1-based
            row_offset += len(batch)
            validate_batch(contract, batch, batch_number, max_logged_errors, report)
            batch["_source_file"] = source_path.name
            batch["_batch_number"] = batch_number
            batch["_run_id"] = run_id
            batch["_ingested_at"] = ingested_at
            batch["_file_sha256"] = report.sha256
            table = pa.Table.from_pandas(batch, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(tmp_path, table.schema)
            writer.write_table(table)
            profile_frames.append(batch[[c for c in batch.columns if not c.startswith("_")]])
            report.batch_count = batch_number
        report.row_count = row_offset
        if writer is not None:
            writer.close()
            writer = None
            tmp_path.replace(final_path)  # atomic swap -> idempotent re-processing
        full = pd.concat(profile_frames, ignore_index=True) if profile_frames else pd.DataFrame()
        report.discovered_schema = discover_schema(full)
        report.staging_path = str(final_path)
        report.status = "SUCCESS"
        report.message = f"{report.row_count} rows in {report.batch_count} batch(es); {report.error_count} type errors"
    except Exception as exc:
        report.status = "FAILED"
        report.message = str(exc)
        if writer is not None:
            writer.close()
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        report.finished_at = datetime.now(UTC)
        log.info(
            "file ingested",
            extra={"dataset": contract.name, "status": report.status, "rows": report.row_count, "errors": report.error_count},
        )
    return report


def normalise_bool(s: pd.Series) -> pd.Series:
    """Map 'True'/'False' (any case) to booleans; anything else to <NA>."""
    return s.str.strip().str.lower().map({"true": True, "false": False}).astype("boolean")


