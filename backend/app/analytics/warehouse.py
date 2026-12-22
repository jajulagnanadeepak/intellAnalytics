"""Read-only queries against the DuckDB star schema built by dbt."""
from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from app.core.config import Settings
from app.core.database import duckdb_connection
from app.core.exceptions import DataNotReadyError

STAR_TABLES = (
    "dim_city", "dim_customers", "dim_stores", "dim_riders", "dim_date", "dim_time",
    "fact_orders", "fact_order_refunds", "fact_experiment_assignments", "fact_store_night_costs",
)


class WarehouseQueries:
    """Small, parameter-free queries used by the data-quality API."""

    def __init__(self, path: Path) -> None:
        if not Path(path).exists():
            raise DataNotReadyError("Analytical warehouse not built yet", details={"path": str(path)})
        self.path = Path(path)

    def table_counts(self) -> dict[str, Any]:
        with duckdb_connection(self.path) as con:
            counts = {t: con.execute(f"select count(*) from analytics.{t}").fetchone()[0] for t in STAR_TABLES}
            status = dict(con.execute("select status, count(*) from analytics.fact_orders group by 1").fetchall())
            night = con.execute(
                "select count(*) filter (where is_delivered), count(*) filter (where is_delivered and is_since_launch),"
                " count(*) filter (where is_delivered and is_since_launch and is_night) from analytics.fact_orders"
            ).fetchone()
        return {
            "tables": counts,
            "fact_orders_by_status": status,
            "delivered_orders_all_weeks": night[0],
            "delivered_orders_since_launch": night[1],
            "delivered_night_orders_since_launch": night[2],
        }

    def refund_validation(self) -> dict[str, Any]:
        with duckdb_connection(self.path) as con:
            row = con.execute(
                """
                select count(*), sum(refund_amount),
                       (select sum(refund_amount) from analytics.fact_orders),
                       count(*) filter (where refund_amount > order_gmv),
                       (select count(*) from analytics.fact_orders where refund_count > 1),
                       count(*) filter (where order_is_night)
                from analytics.fact_order_refunds
                """
            ).fetchone()
        return {
            "refund_rows": row[0],
            "refund_total_fact_refunds": round(row[1] or 0, 2),
            "refund_total_on_fact_orders": round(row[2] or 0, 2),
            "totals_match_no_double_count": abs((row[1] or 0) - (row[2] or 0)) < 0.01,
            "refunds_above_order_gmv": row[3],
            "orders_with_multiple_refunds": row[4],
            "refunds_on_night_orders": row[5],
        }


class AnalyticsWarehouse:
    """Read-only access to the star schema for the analytical services."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = Path(settings.duckdb_path)
        if not self.path.exists():
            raise DataNotReadyError("Analytical warehouse not built yet. Run `python -m app.pipelines.run` first.",
                                    details={"path": str(self.path)})
        self.settings_key = (settings.analysis_seed, settings.bootstrap_replicates, settings.permutation_replicates)

    def df(self, sql: str, params: list | None = None) -> pd.DataFrame:
        """Run a query and return a DataFrame."""
        try:
            with duckdb_connection(self.path) as con:
                return con.execute(sql, params or []).df()
        except duckdb.IOException as exc:
            raise DataNotReadyError("The warehouse is being replaced. Try again in a moment.") from exc
        except duckdb.CatalogException as exc:
            raise DataNotReadyError("The warehouse was built by an older pipeline version. Re-run `python -m app.pipelines.run`.",
                                    details={"error": str(exc).splitlines()[0]}) from exc

    def records(self, sql: str, params: list | None = None) -> list[dict[str, Any]]:
        return to_records(self.df(sql, params))

    def one(self, sql: str, params: list | None = None) -> dict[str, Any]:
        return self.records(sql, params)[0]


def to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """DataFrame -> JSON-safe records (NaN/NaT to None, NumPy scalars to Python, dates to ISO text)."""
    return [{str(k): clean_value(v) for k, v in row.items()} for row in df.to_dict("records")]


def clean_value(v: Any) -> Any:
    """Convert one value to a JSON-safe Python value."""
    if isinstance(v, dict):
        return {str(k): clean_value(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [clean_value(x) for x in v]
    if v is None or v is pd.NaT or v is pd.NA:
        return None
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, pd.Timestamp):
        return v.date().isoformat() if v == v.normalize() else v.isoformat()
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v
