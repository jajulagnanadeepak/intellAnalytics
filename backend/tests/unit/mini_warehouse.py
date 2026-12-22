"""A tiny warehouse built by the real cleaning code and the real dbt model files, from hand-made orders.

Night stores: SBEN00, SBEN01, SMUM00. Nights in the window: 28, 29 and 30 September = 9 store-nights, of
which 5 have no delivered order. Every night order is worth 0.22 x 500 + 25 - 58 - 7 = 70 before store cost.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import jinja2
import pandas as pd

from app.core.config import REPO_ROOT, Settings
from app.pipelines.cleaning import clean_all
from tests.unit.test_cleaning import _raw

NIGHT = {"delivery_fee": "25.0", "promised_minutes": "15", "delivered_minutes": "15.0"}
BEN1, BEN2 = {"store_id": "SBEN00"}, {"store_id": "SBEN01"}
MUM = {"store_id": "SMUM00", "rider_id": "RMUM000", "city": "Mumbai", "customer_id": "C000003"}
ORDERS = [
    {"order_id": "O0000001", "created_at": "2026-09-27 12:00:00"},                                         # before launch
    {"order_id": "O0000002", "created_at": "2026-09-28 00:00:00", **BEN1, **NIGHT},                        # first second of launch
    {"order_id": "O0000003", "created_at": "2026-09-28 03:59:59", **BEN1, **NIGHT},                        # last second of night
    {"order_id": "O0000004", "created_at": "2026-09-28 01:00:00", **BEN2, **NIGHT, "customer_id": "C000002"},
    {"order_id": "O0000005", "created_at": "2026-09-28T19:30:00Z", "source_system": "legacy_pos", **BEN1, **NIGHT},  # 01:00 IST on the 29th
    {"order_id": "O0000006", "created_at": "2026-09-29 02:00:00", **MUM, **NIGHT, "delivered_minutes": "16.0"},      # late
    {"order_id": "O0000007", "created_at": "2026-09-29 02:00:00", **BEN2, **NIGHT, "status": "CANCELLED", "delivered_minutes": ""},
    {"order_id": "O0000008", "created_at": "2026-09-28 04:00:00", **BEN1},                                 # first second of day
    {"order_id": "O0000009", "created_at": "2026-09-30 12:00:00", **BEN1},                                 # last day of the window
    {"order_id": "O0000006-R", "created_at": "2026-09-29 08:00:00", **MUM, "status": "REFUNDED", "gmv": "-200.0", "delivery_fee": "0.0",
     "promised_minutes": "15", "delivered_minutes": ""},                                                   # refund stamped by day
    {"order_id": "O0000009", "created_at": "2026-09-30 12:00:00", **BEN1},                                 # duplicate
]
MARTS = ["dim_city", "dim_customers", "dim_date", "dim_riders", "dim_stores", "dim_time", "fact_experiment_assignments", "fact_orders",
         "fact_order_refunds", "fact_store_night_costs", "fact_order_contribution", "fact_raw_order_rows", "fact_duplicate_rows_removed",
         "mart_order_360"]
VARS = {"launch_date": "2026-09-28", "night_start_hour": 0, "night_end_hour": 4}


def _lineage(df: pd.DataFrame, name: str) -> pd.DataFrame:
    df = df.astype(str)
    df["_source_row_number"] = range(2, 2 + len(df))
    df["_source_file"], df["_run_id"], df["_ingested_at"] = name, "unit", "2026-12-21T00:00:00+00:00"
    return df


def build(root: Path) -> Settings:
    settings = Settings(_env_file=None, data_dir=root, bootstrap_replicates=200, permutation_replicates=200)
    customers = pd.DataFrame({"customer_id": [f"C00000{i}" for i in (1, 2, 3, 4)], "city": ["Bengaluru", "Bengaluru", "Mumbai", "Mumbai"],
                              "signup_date": "2026-01-01"})
    staged = {
        "orders": _raw(ORDERS),
        "customers": _lineage(customers, "customers.csv"),
        "stores": _lineage(pd.DataFrame({"store_id": ["SBEN00", "SBEN01", "SBEN04", "SMUM00"], "city": ["Bengaluru"] * 3 + ["Mumbai"],
                                         "night_enabled": ["True", "True", "False", "True"]}), "stores.csv"),
        "riders": _lineage(pd.DataFrame({"rider_id": ["RBEN000", "RMUM000"], "city": ["Bengaluru", "Mumbai"]}), "riders.csv"),
        "experiment_assignment": _lineage(pd.DataFrame({"customer_id": customers["customer_id"], "assigned_at": "2026-09-28",
                                                        "experiment_group": ["free_delivery", "control", "control", "free_delivery"]}), "e.csv"),
        "cost_rider_by_hour": _lineage(pd.DataFrame({"hour": range(24), "rider_cost_per_order": [58.0] * 4 + [42.0] * 2 + [34.0] * 16 + [42.0] * 2}), "r.csv"),
        "cost_sheet": _lineage(pd.DataFrame({"gross_margin_on_goods": [0.22], "packaging_cost_per_order": [7.0],
                                             "night_store_cost_per_store_per_night_inr": [2300.0], "notes": ["n"]}), "c.json"),
    }
    result = clean_all(staged, datetime(2026, 9, 28, tzinfo=ZoneInfo("Asia/Kolkata")))
    for folder, tables in ((settings.staging_dir, staged), (settings.cleaned_dir, result.tables), (settings.quarantine_dir, result.quarantine)):
        folder.mkdir(parents=True, exist_ok=True)
        for name, df in tables.items():
            df.to_parquet(folder / f"{name}.parquet", index=False)

    def parquet(folder: Path):
        return lambda name: f"read_parquet('{(folder / f'{name}.parquet').as_posix()}')"

    env = {"ref": lambda n: f"{'staging' if n.startswith('stg_') else 'analytics'}.{n}", "var": VARS.__getitem__,
           "cleaned": parquet(settings.cleaned_dir), "staged": parquet(settings.staging_dir), "quarantined": parquet(settings.quarantine_dir)}
    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(settings.duckdb_path)) as con:
        con.execute("create schema staging; create schema analytics")
        for path in sorted((REPO_ROOT / "dbt/models/staging").glob("*.sql")):
            con.execute(f"create view staging.{path.stem} as {jinja2.Template(path.read_text(encoding='utf-8')).render(env)}")
        for name in MARTS:
            sql = (REPO_ROOT / f"dbt/models/marts/{name}.sql").read_text(encoding="utf-8")
            con.execute(f"create table analytics.{name} as {jinja2.Template(sql).render(env)}")
    return settings
