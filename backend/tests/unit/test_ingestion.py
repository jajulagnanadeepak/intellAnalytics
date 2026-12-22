"""Unit tests for the ingestion framework."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from app.core.exceptions import SchemaValidationError
from app.pipelines.contracts import COST_SHEET, RIDERS, STORES
from app.pipelines.ingestion import discover_schema, ingest_file, validate_columns


def _write(path: Path, text: str) -> Path:
    path.write_text(text)
    return path


def test_discover_schema_infers_types() -> None:
    df = pd.DataFrame({"a": ["1", "2"], "b": ["1.5", "2"], "c": ["True", "False"], "d": ["2026-01-01", "2026-01-02"], "e": ["x", ""]})
    s = discover_schema(df)
    assert [s[k]["inferred_type"] for k in "abcde"] == ["int", "float", "bool", "date", "string"]
    assert s["e"]["null_or_empty"] == 1


def test_missing_required_column_is_fatal() -> None:
    with pytest.raises(SchemaValidationError):
        validate_columns(STORES, ["store_id", "city"])


def test_unexpected_column_is_reported_not_fatal() -> None:
    drift = validate_columns(RIDERS, ["rider_id", "city", "vehicle"])
    assert drift["unexpected"] == ["vehicle"] and drift["missing"] == []


def test_ingest_csv_logs_type_errors_and_keeps_rows(tmp_path: Path) -> None:
    src = _write(tmp_path / "stores.csv", "store_id,city,night_enabled\nSBEN00,Bengaluru,True\nBAD,Mumbai,maybe\n")
    r = ingest_file(STORES, src, tmp_path / "staging", run_id="t1", batch_size=1)
    assert r.status == "SUCCESS" and r.row_count == 2 and r.batch_count == 2
    assert r.error_counts_by_type == {"store_id:invalid_id": 1, "night_enabled:invalid_bool": 1}
    assert {e.source_row_number for e in r.errors} == {3}
    staged = pd.read_parquet(r.staging_path)
    assert staged["store_id"].tolist() == ["SBEN00", "BAD"]  # raw values preserved, not fixed
    for col in ("_source_file", "_source_row_number", "_batch_number", "_run_id", "_ingested_at", "_file_sha256"):
        assert col in staged.columns


def test_reingestion_is_idempotent(tmp_path: Path) -> None:
    src = _write(tmp_path / "riders.csv", "rider_id,city\nRBEN000,Bengaluru\nRMUM001,Mumbai\n")
    a = ingest_file(RIDERS, src, tmp_path / "staging", run_id="a")
    b = ingest_file(RIDERS, src, tmp_path / "staging", run_id="b")
    staged = pd.read_parquet(b.staging_path)
    assert a.sha256 == b.sha256 and len(staged) == 2  # replaced, not appended
    assert not list((tmp_path / "staging").glob(".*.tmp"))


def test_ingest_json_source(tmp_path: Path) -> None:
    src = _write(tmp_path / "cost_sheet.json", json.dumps({"gross_margin_on_goods": 0.22, "packaging_cost_per_order": 7.0,
                                                          "night_store_cost_per_store_per_night_inr": 2300.0, "notes": "n"}))
    r = ingest_file(COST_SHEET, src, tmp_path / "staging", run_id="j")
    assert r.status == "SUCCESS" and r.row_count == 1 and r.error_count == 0


def test_raw_file_is_not_modified(tmp_path: Path) -> None:
    src = _write(tmp_path / "riders.csv", "rider_id,city\nRBEN000,Bengaluru\n")
    before = src.read_bytes()
    ingest_file(RIDERS, src, tmp_path / "staging", run_id="x")
    assert src.read_bytes() == before
