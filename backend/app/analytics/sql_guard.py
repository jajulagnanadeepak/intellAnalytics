"""Runs user-written or generated SQL safely.

Four independent layers, so one mistake is not enough:
1. the SQL is parsed, and only one SELECT over allow-listed tables and functions passes;
2. the DuckDB file is opened read-only;
3. DuckDB's file and network access is switched off and its settings are locked;
4. time, memory and rows are limited.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

import duckdb
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.analytics.warehouse import AnalyticsWarehouse, to_records
from app.core.exceptions import DataNotReadyError, QueryFailedError, UnsafeQueryError

MAX_SQL_LENGTH = 10_000
TABLES: dict[str, str] = {
    "mart_order_360": "One row per delivered order with city, week, hour, period, experiment group, margin components. Best starting point.",
    "fact_orders": "One row per cleaned order, delivered or cancelled.",
    "fact_order_contribution": "One row per delivered order with contribution-margin components.",
    "fact_order_refunds": "One row per refund, linked to its order.",
    "fact_store_night_costs": "One row per night-enabled store and night since launch, with or without orders. Source of the fixed store cost.",
    "fact_experiment_assignments": "One row per customer: free_delivery or control.",
    "fact_raw_order_rows": "One row per line of the raw file (audit).",
    "fact_duplicate_rows_removed": "One row per duplicate moved to quarantine (audit).",
    "dim_city": "Cities.", "dim_customers": "Customers.", "dim_stores": "Stores.", "dim_riders": "Riders.",
    "dim_date": "Calendar with study week.", "dim_time": "Minute of day with rider cost.",
}
# Financial detail is closed to roles without the finance area: whole tables, and single columns in the others.
FINANCE_TABLES = {"fact_order_contribution", "fact_store_night_costs"}
FINANCE_COLUMNS: dict[str, tuple[str, ...]] = {
    "mart_order_360": ("net_revenue", "rider_cost", "packaging_cost", "variable_margin", "night_store_cost_allocated", "contribution_margin"),
    "fact_orders": ("net_revenue", "rider_cost", "packaging_cost"),
    "dim_time": ("rider_cost_per_order",),
}
_ROOTS = (exp.Select, exp.SetOperation)
_FORBIDDEN = (exp.DML, exp.DDL, exp.Command, exp.Into, exp.Pragma, exp.Set, exp.Attach, exp.Detach, exp.Copy, exp.Use, exp.Parameter, exp.Placeholder)
_TABLE_FUNCTIONS = (exp.Unnest, exp.GenerateSeries)
# Functions sqlglot has no class for. Anything else unknown is refused.
_EXTRA_FUNCTIONS = {"isodow", "dayname", "monthname", "weekofyear", "yearofweek", "regr_slope", "regr_r2", "regr_intercept", "mad", "epoch", "datediff", "date_diff",
                    "list_contains", "even", "bool_and", "bool_or", "range"}


@dataclass(frozen=True)
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool
    duration_ms: float


def validate(sql: str, *, finance: bool = True) -> str:
    """Return the statement to execute if it is allowed, otherwise raise ``UnsafeQueryError`` with a reason the user can act on.

    Without finance access every table is replaced by a subquery that lacks the financial columns. They then do not exist
    for the query, whatever syntax (``*``, aliases, positions) is used to reach them.
    """
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeQueryError("Enter a query.")
    if len(sql) > MAX_SQL_LENGTH:
        raise UnsafeQueryError(f"The query is longer than {MAX_SQL_LENGTH:,} characters.")
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except SqlglotError as exc:
        raise UnsafeQueryError("The query could not be parsed.", details={"error": str(exc).splitlines()[0][:300]}) from exc
    if len(statements) != 1:
        raise UnsafeQueryError("Run one statement at a time.")
    tree = statements[0]
    if not isinstance(tree, _ROOTS):
        raise UnsafeQueryError("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise UnsafeQueryError("Only SELECT queries are allowed.", details={"found": type(node).__name__})
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            if isinstance(t.this, _TABLE_FUNCTIONS):
                continue
            raise UnsafeQueryError("Table functions and file access are not allowed.")
        name, schema = t.name.lower(), t.db.lower()
        if t.catalog or schema not in ("", "analytics"):
            raise UnsafeQueryError(f"Table '{t.sql(dialect='duckdb')}' is not available.", details={"allowed": sorted(TABLES)})
        if not schema and name in ctes:
            continue
        if name not in TABLES:
            raise UnsafeQueryError(f"Table '{t.name}' is not available.", details={"allowed": sorted(TABLES)})
        if not schema:
            raise UnsafeQueryError(f"Write the schema too: analytics.{name}")
        if not finance and name in FINANCE_TABLES:
            raise UnsafeQueryError("Your role does not include financial data.")
    for f in tree.find_all(exp.Anonymous):
        if f.name.lower() not in _EXTRA_FUNCTIONS:
            raise UnsafeQueryError(f"Function '{f.name}' is not allowed.")
    if finance:
        return sql
    for t in list(tree.find_all(exp.Table)):
        hidden = FINANCE_COLUMNS.get(t.name.lower()) if t.db else None
        if hidden:
            alias = t.args.get("alias") or exp.TableAlias(this=exp.to_identifier(t.name))
            inner = sqlglot.parse_one(f"select * exclude ({', '.join(hidden)}) from analytics.{t.name.lower()}", read="duckdb")
            t.replace(exp.Subquery(this=inner, alias=alias.copy(), joins=t.args.get("joins")))
    return tree.sql(dialect="duckdb")


def run(warehouse: AnalyticsWarehouse, sql: str, *, finance: bool = True, max_rows: int | None = None) -> QueryResult:
    """Validate and execute. Raises instead of returning partial or doubtful results."""
    executable = validate(sql, finance=finance)
    settings = warehouse.settings
    limit = min(max_rows or settings.sql_max_rows, settings.sql_max_rows)
    start, timed_out = time.perf_counter(), threading.Event()
    try:
        con = duckdb.connect(str(warehouse.path), read_only=True)
    except duckdb.Error as exc:
        raise DataNotReadyError("The warehouse is being replaced. Try again in a moment.") from exc
    try:
        # A cursor's settings are shared by all connections to this file in the process. Memory and threads are therefore left alone here
        # and external access is only ever switched off, which no other query of this application needs.
        con.execute("set enable_external_access=false")

        def stop() -> None:
            timed_out.set()
            con.interrupt()

        timer = threading.Timer(settings.sql_timeout_seconds, stop)
        timer.start()
        try:
            df = con.execute(f"select * from (\n{executable}\n) as q limit {limit + 1}").df()
        finally:
            timer.cancel()
    except duckdb.InterruptException as exc:
        raise QueryFailedError(f"The query was stopped after {settings.sql_timeout_seconds:.0f} seconds.") from exc
    except duckdb.Error as exc:
        if timed_out.is_set():
            raise QueryFailedError(f"The query was stopped after {settings.sql_timeout_seconds:.0f} seconds.") from exc
        raise QueryFailedError("The database rejected the query.", details={"error": str(exc).splitlines()[0][:400]}) from exc
    finally:
        con.close()
    return QueryResult(sql.strip(), [str(c) for c in df.columns], to_records(df.head(limit)), len(df) > limit, round((time.perf_counter() - start) * 1000, 1))


def schema(warehouse: AnalyticsWarehouse, *, finance: bool = True) -> list[dict[str, Any]]:
    """Tables and columns a user may query."""
    cols = warehouse.records("select table_name, column_name, data_type from information_schema.columns where table_schema = 'analytics' "
                             "order by table_name, ordinal_position")
    out = []
    for name, description in TABLES.items():
        if not finance and name in FINANCE_TABLES:
            continue
        columns = [{"name": c["column_name"], "type": c["data_type"]} for c in cols
                   if c["table_name"] == name and (finance or c["column_name"] not in FINANCE_COLUMNS.get(name, ()))]
        if columns:
            out.append({"table": f"analytics.{name}", "description": description, "columns": columns})
    return out
