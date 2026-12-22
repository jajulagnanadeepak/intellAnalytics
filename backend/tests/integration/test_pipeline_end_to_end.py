"""End-to-end: real dataset -> pipeline -> metadata DB -> star schema -> API.

The expected numbers below were observed on Night Owl v1.1 and are asserted so
that any change to a cleaning rule that moves them is caught.
"""
from __future__ import annotations

import duckdb
import pandas as pd
import pytest

pytestmark = pytest.mark.integration


def test_pipeline_succeeds_and_reconciles(pipeline_env) -> None:
    s = pipeline_env["summary"]
    assert s["status"] == "SUCCESS"
    rc = s["row_counts"]
    assert rc["raw_order_rows"] == 340_249
    assert rc["test_rows_removed"] == 917
    assert rc["duplicate_rows_removed"] == 3_685
    assert rc["refund_rows_split"] == 10_005
    assert rc["cleaned_orders"] == 325_642
    assert rc["cleaned_delivered_orders"] == 316_981
    assert rc["reconciles"] is True
    assert s["dbt"]["success"] and not s["dbt"]["failed"]


def test_raw_files_preserved_read_only(pipeline_env) -> None:
    raw = pipeline_env["settings"].raw_dataset_dir
    names = {p.name for p in raw.iterdir()}
    assert {"orders.csv", "customers.csv", "stores.csv", "riders.csv", "experiment_assignment.csv",
            "cost_sheet.json", "cost_rider_by_hour.csv", "questions.md", "README.md"} <= names
    assert all(not (p.stat().st_mode & 0o222) for p in raw.iterdir())


def test_second_run_is_idempotent(pipeline_env) -> None:
    from app.pipelines.run import run_pipeline
    again = run_pipeline(pipeline_env["settings"], trigger="test")  # dbt rebuild must also work twice
    assert again["row_counts"] == pipeline_env["summary"]["row_counts"]
    from app.core.database import session_scope
    from app.models import FileIngestion
    with session_scope() as s:
        statuses = {f.status for f in s.scalars(__import__("sqlalchemy").select(FileIngestion).where(FileIngestion.run_id == again["run_id"]))}
    assert statuses == {"SKIPPED"}


# ------------------------------------------------------------------ data validation on cleaned outputs
@pytest.fixture(scope="module")
def cleaned(pipeline_env) -> dict[str, pd.DataFrame]:
    d = pipeline_env["settings"].cleaned_dir
    return {n: pd.read_parquet(d / f"{n}.parquet") for n in ("orders", "order_refunds", "customers", "stores")}


def test_cleaned_orders_unique_and_canonical(cleaned) -> None:
    o = cleaned["orders"]
    assert o["order_id"].is_unique
    assert set(o["city"].unique()) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
    assert set(o["status"].unique()) == {"DELIVERED", "CANCELLED"}
    assert not o["order_id"].str.startswith("T").any() and (o["gmv"] > 0).all()


def test_timestamps_normalised_with_provenance(cleaned) -> None:
    o = cleaned["orders"]
    assert o["created_at_ist"].notna().all() and o["created_at_raw"].notna().all()
    assert ((o["created_at_ist"] - o["created_at_utc"]) == pd.Timedelta(minutes=330)).all()
    assert (o["is_night"] == (o["created_at_ist"].dt.hour < 4)).all()
    assert not (o["is_night"] & ~o["is_since_launch"]).any()  # night delivery did not exist before launch


def test_refunds_link_and_are_not_double_counted(cleaned) -> None:
    o, r = cleaned["orders"], cleaned["order_refunds"]
    assert r["refund_id"].is_unique and r["order_id"].isin(o["order_id"]).all()
    assert abs(o["refund_amount"].sum() - r["refund_amount"].sum()) < 0.01


def test_star_schema_counts(pipeline_env) -> None:
    con = duckdb.connect(str(pipeline_env["settings"].duckdb_path), read_only=True)
    try:
        counts = {t: con.execute(f"select count(*) from analytics.{t}").fetchone()[0] for t in
                  ("fact_orders", "fact_order_refunds", "fact_experiment_assignments", "fact_store_night_costs",
                   "dim_customers", "dim_stores", "dim_riders", "dim_city", "dim_time")}
    finally:
        con.close()
    assert counts == {"fact_orders": 325_642, "fact_order_refunds": 10_005, "fact_experiment_assignments": 42_000,
                      "fact_store_night_costs": 16 * 56, "dim_customers": 42_000, "dim_stores": 28, "dim_riders": 240,
                      "dim_city": 4, "dim_time": 1_440}


# ------------------------------------------------------------------ API
def test_health(client) -> None:
    assert client.get("/health").json()["status"] == "ok"
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"


@pytest.mark.parametrize("path", [
    "inventory", "raw-counts", "cleaned-counts", "duplicates", "city-normalization", "timezone",
    "test-orders", "refunds", "missing-values", "issues", "score",
])
def test_data_quality_endpoints_respond(client, path) -> None:
    r = client.get(f"/api/v1/data-quality/{path}")
    assert r.status_code == 200, r.text


def test_api_numbers_match_pipeline(client) -> None:
    assert client.get("/api/v1/data-quality/timezone").json()["data"]["raw_utc_rows"] == 102_224
    assert client.get("/api/v1/data-quality/duplicates").json()["data"]["rows_removed"] == 3_685
    assert client.get("/api/v1/data-quality/test-orders").json()["data"]["rows_removed"] == 917
    issues = client.get("/api/v1/data-quality/issues").json()["issues"]
    assert [i["issue_number"] for i in issues] == list(range(1, 11))
    assert all(i["validation_passed"] for i in issues)
    score = client.get("/api/v1/data-quality/score").json()
    assert score["cleaned"]["score"] == 100.0 and score["raw"]["score"] < 100
    refunds = client.get("/api/v1/data-quality/refunds").json()["data"]["warehouse"]
    assert refunds["totals_match_no_double_count"] is True


def test_pipeline_history_and_errors(client) -> None:
    runs = client.get("/api/v1/pipeline/runs").json()["runs"]
    assert len(runs) >= 1 and runs[0]["status"] == "SUCCESS"
    r = client.get("/api/v1/pipeline/runs/999999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert client.get("/api/v1/data-quality/issues/unknown").status_code == 404
