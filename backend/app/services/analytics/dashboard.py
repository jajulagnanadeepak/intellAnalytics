"""Filterable dashboard metrics. One aggregation is used for every card, chart, table and export, so they always agree."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from app.analytics.glossary import BY_KEY
from app.analytics.warehouse import to_records
from app.core.cache import cached_analysis
from app.core.exceptions import NotFoundError
from app.schemas.platform import DashboardFilters
from app.services.analytics.base import AnalyticsService

KPI_KEYS = ("orders", "gmv", "net_gmv", "net_revenue", "contribution_margin", "margin_per_order", "aov", "night_share", "repeat_rate", "on_time_pct",
            "refund_rate", "avg_delivery_minutes")
FINANCE_FIELDS = {"net_revenue", "rider_cost", "packaging_cost", "store_cost", "variable_margin", "contribution_margin", "margin_per_order", "discount_margin_cost",
                  "goods_margin", "cost_per_order"}

# dimension -> column of mart_order_360
DIMENSIONS = {"city": "city", "store": "store_id", "week": "study_week", "day": "date_day", "hour": "hour_ist", "period": "period", "group": "experiment_group"}
# dimension -> column of the store-night query below. Hour and group are properties of orders, not of store-nights.
_STORE_NIGHT_DIMENSIONS = {"city": "city", "store": "store_id", "week": "study_week", "day": "date_day"}

_AGGREGATES = """
    count(*) as orders, sum(gmv) as gmv, sum(refund_amount) as refunds, sum(discount) as discounts, sum(delivery_fee) as delivery_fees,
    sum(net_revenue) as net_revenue, sum(rider_cost) as rider_cost, sum(packaging_cost) as packaging_cost, sum(variable_margin) as variable_margin,
    sum(night_store_cost_allocated) as allocated_store_cost, count(*) filter (where is_night) as night_orders,
    count(*) filter (where on_time) as on_time_orders, sum(delivered_minutes)::double as delivery_minutes, count(distinct customer_id) as customers
"""
_STORE_NIGHTS = """(select n.night_store_cost, n.is_zero_order_night, n.store_id, c.city_name as city, n.night_date as date_day, d.study_week
    from analytics.fact_store_night_costs n join analytics.dim_city c using (city_id) join analytics.dim_date d on d.date_key = n.night_date_key)"""
_SUMS = ["orders", "gmv", "refunds", "discounts", "delivery_fees", "net_revenue", "rider_cost", "packaging_cost", "variable_margin", "allocated_store_cost",
         "night_orders", "on_time_orders", "delivery_minutes", "customers", "store_cost", "store_nights", "zero_order_store_nights"]


def _in(column: str, values: tuple, params: list) -> str:
    params.extend(values)
    return f"{column} in ({', '.join('?' * len(values))})"


def _shared_conditions(f: DashboardFilters, params: list) -> list[str]:
    """Conditions that apply to orders and to store-nights alike."""
    out = []
    if f.city:
        out.append(_in("city", f.city, params))
    if f.store:
        out.append(_in("store_id", f.store, params))
    if f.week:
        out.append(_in("study_week", f.week, params))
    if f.date_from:
        params.append(f.date_from)
        out.append("date_day >= ?")
    if f.date_to:
        params.append(f.date_to)
        out.append("date_day <= ?")
    return out


def order_conditions(f: DashboardFilters) -> tuple[str, list]:
    """WHERE clause over mart_order_360 with bound parameters; user values never enter the SQL text."""
    params: list = []
    out = _shared_conditions(f, params)
    if f.period:
        params.append(f.period)
        out.append("period = ?")
    if f.hour_from is not None:
        params.append(f.hour_from)
        out.append("hour_ist >= ?")
    if f.hour_to is not None:
        params.append(f.hour_to)
        out.append("hour_ist <= ?")
    if f.group:
        params.append(f.group)
        out.append("experiment_group = ?")
    if f.cohort:
        weeks = tuple(c for c in f.cohort if c != 0)
        parts = [_in("night_cohort_week", weeks, params)] if weeks else []
        if 0 in f.cohort:
            parts.append("night_cohort_week is null")
        out.append(f"({' or '.join(parts)})")
    return " and ".join(out) or "true", params


def uses_allocated_cost(f: DashboardFilters) -> bool:
    """True when the selection cuts through a store-night, so only the selected orders' share of its cost belongs to it."""
    return bool(f.group or f.cohort or f.hour_from is not None or f.hour_to is not None)


def add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    orders, gmv = df["orders"].where(df["orders"] > 0), df["gmv"].where(df["gmv"] > 0)
    df["net_gmv"] = df["gmv"] - df["refunds"]
    df["contribution_margin"] = df["variable_margin"] - df["store_cost"]
    df["margin_per_order"] = df["contribution_margin"] / orders
    df["cost_per_order"] = (df["rider_cost"] + df["packaging_cost"] + df["store_cost"]) / orders
    df["aov"] = df["gmv"] / orders
    df["night_share"] = 100 * df["night_orders"] / orders
    df["on_time_pct"] = 100 * df["on_time_orders"] / orders
    df["refund_rate"] = 100 * df["refunds"] / gmv
    df["discount_rate"] = 100 * df["discounts"] / gmv
    df["avg_delivery_minutes"] = df["delivery_minutes"] / orders
    return df


class DashboardService(AnalyticsService):
    """All methods take the same filters. ``finance=False`` removes cost and margin fields for roles without access."""

    # ------------------------------------------------------------------ filter values
    @cached_analysis
    def options(self) -> dict[str, Any]:
        q = self.warehouse
        return {
            "cities": [r["city_name"] for r in q.records("select city_name from analytics.dim_city order by 1")],
            "stores": q.records("select store_id, city_name as city, night_enabled from analytics.dim_stores order by 1"),
            "weeks": q.records("select study_week as week, min(date_day) as start, max(date_day) as end, bool_and(is_since_launch) as since_launch "
                               "from analytics.dim_date where is_in_order_window group by 1 order by 1"),
            "cohorts": [r["w"] for r in q.records("select distinct night_cohort_week as w from analytics.mart_order_360 where night_cohort_week is not null order by 1")],
            "groups": ["free_delivery", "control"],
            **q.one("select min(date_day) as first_date, max(date_day) as last_date from analytics.mart_order_360"),
            "launch_date": self.settings.launch_ts_ist.date().isoformat(),
        }

    def _check(self, f: DashboardFilters) -> None:
        o = self.options()
        known_stores = {s["store_id"] for s in o["stores"]}
        for label, values, known in (("city", f.city, set(o["cities"])), ("store", f.store, known_stores), ("week", f.week, {w["week"] for w in o["weeks"]}),
                                     ("cohort", f.cohort, {0, *o["cohorts"]})):
            unknown = [v for v in values if v not in known]
            if unknown:
                raise NotFoundError(f"Unknown {label}: {', '.join(map(str, unknown))}", details={"filter": label, "allowed": sorted(known)})

    # ------------------------------------------------------------------ aggregation
    @cached_analysis
    def aggregate(self, f: DashboardFilters, by: tuple[str, ...] = ()) -> pd.DataFrame:
        """Sums and ratios for the selection, optionally split by dimensions."""
        self._check(f)
        where, params = order_conditions(f)
        keys = ", ".join(f"{DIMENSIONS[d]} as {d}" for d in by)
        group = " group by all" if by else ""
        df = self.warehouse.df(f"select {keys + ',' if keys else ''} {_AGGREGATES} from analytics.mart_order_360 where {where}{group}", params)

        order_level = uses_allocated_cost(f) or any(d in ("hour", "group") for d in by)
        if f.period == "day":
            df["store_cost"] = 0.0
        elif order_level:
            df["store_cost"] = df["allocated_store_cost"]
        else:
            df = self._with_store_nights(df, f, by)
        for c in _SUMS:
            if c not in df:
                df[c] = 0
        df[_SUMS] = df[_SUMS].fillna(0)
        df[["orders", "night_orders", "on_time_orders", "customers", "store_nights", "zero_order_store_nights"]] = \
            df[["orders", "night_orders", "on_time_orders", "customers", "store_nights", "zero_order_store_nights"]].astype("int64")
        df = add_ratios(df)
        return df.sort_values(list(by)).reset_index(drop=True) if by else df

    def _with_store_nights(self, df: pd.DataFrame, f: DashboardFilters, by: tuple[str, ...]) -> pd.DataFrame:
        """Attach the full cost of every selected store-night, including those without orders."""
        params: list = []
        where = " and ".join(_shared_conditions(f, params)) or "true"
        dims = [d for d in by if d != "period"]
        keys = ", ".join(f"{_STORE_NIGHT_DIMENSIONS[d]} as {d}" for d in dims)
        cost = self.warehouse.df(
            f"select {keys + ',' if keys else ''} coalesce(sum(night_store_cost), 0) as store_cost, count(*) as store_nights, "
            f"count(*) filter (where is_zero_order_night) as zero_order_store_nights from {_STORE_NIGHTS} where {where}{' group by all' if dims else ''}", params)
        if not by:
            return pd.concat([df, cost], axis=1)
        if "period" in by:
            cost["period"] = "night"
            cost = cost[cost["store_nights"] > 0]
        return df.merge(cost, on=list(by), how="outer")  # outer: a store-night without orders must stay visible

    # ------------------------------------------------------------------ KPIs
    @cached_analysis
    def _repeat(self, f: DashboardFilters) -> dict[str, int]:
        where, params = order_conditions(f)
        return self.warehouse.one(f"with n as (select customer_id, count(*) as k from analytics.mart_order_360 where is_night and {where} group by 1) "
                                  "select count(*) as customers, count(*) filter (where k >= 2) as repeaters from n", params)

    def _values(self, f: DashboardFilters) -> dict[str, dict[str, float | None]]:
        r = to_records(self.aggregate(f))[0]
        rep = self._repeat(f)
        parts: dict[str, tuple[Any, Any, Any]] = {
            "orders": (r["orders"], r["orders"], None), "gmv": (r["gmv"], r["gmv"], None), "net_gmv": (r["net_gmv"], r["net_gmv"], None),
            "net_revenue": (r["net_revenue"], r["net_revenue"], None), "contribution_margin": (r["contribution_margin"], r["contribution_margin"], None),
            "margin_per_order": (r["margin_per_order"], r["contribution_margin"], r["orders"]), "aov": (r["aov"], r["gmv"], r["orders"]),
            "night_share": (r["night_share"], r["night_orders"], r["orders"]),
            "repeat_rate": (100 * rep["repeaters"] / rep["customers"] if rep["customers"] else None, rep["repeaters"], rep["customers"]),
            "on_time_pct": (r["on_time_pct"], r["on_time_orders"], r["orders"]), "refund_rate": (r["refund_rate"], r["refunds"], r["gmv"]),
            "avg_delivery_minutes": (r["avg_delivery_minutes"], r["delivery_minutes"], r["orders"]),
        }
        return {k: {"value": v if r["orders"] or k in ("orders", "gmv") or (k == "contribution_margin" and v) else None, "numerator": n, "denominator": d}
                for k, (v, n, d) in parts.items()}

    def _previous(self, f: DashboardFilters) -> DashboardFilters | None:
        """The equally long period just before the selected dates, if the data covers all of it."""
        if f.week or f.cohort:
            return None
        o = self.options()
        first, last = date.fromisoformat(o["first_date"]), date.fromisoformat(o["last_date"])
        start, end = max(f.date_from or first, first), min(f.date_to or last, last)
        days = (end - start).days + 1
        if days < 1 or start - timedelta(days=days) < first:
            return None
        return f.model_copy(update={"date_from": start - timedelta(days=days), "date_to": start - timedelta(days=1)})

    def kpis(self, f: DashboardFilters, finance: bool) -> dict[str, Any]:
        values, prev_f = self._values(f), self._previous(f)
        previous = self._values(prev_f) if prev_f else None
        kpis = []
        for key in KPI_KEYS:
            m = BY_KEY[key]
            if m.finance and not finance:
                continue
            before = previous[key]["value"] if previous else None
            now = values[key]["value"]
            change = None
            if now is not None and before is not None and before > 0:
                change = now - before if m.unit == "pct" else 100 * (now / before - 1)
            kpis.append({"key": key, "name": m.name, "unit": m.unit, **values[key], "previous": before, "change": change,
                         "change_unit": "points" if m.unit == "pct" else "pct", "higher_is_better": m.higher_is_better, "definition": m.definition,
                         "formula": m.formula, "numerator_label": m.numerator, "denominator_label": m.denominator, "source": m.source})
        return {"kpis": kpis, "empty": values["orders"]["value"] == 0,
                "comparison_period": {"from": prev_f.date_from, "to": prev_f.date_to} if prev_f else None,
                "cost_basis": self.cost_basis(f)}

    @staticmethod
    def cost_basis(f: DashboardFilters) -> dict[str, str]:
        if f.period == "day":
            return {"key": "none", "note": "Day orders carry no night store cost."}
        if uses_allocated_cost(f):
            return {"key": "allocated", "note": "Hour, group and cohort filters select part of a night. Store cost is the share of the selected orders."}
        return {"key": "full", "note": "Store cost includes every selected store-night, with or without orders."}

    # ------------------------------------------------------------------ charts and tables
    def breakdown(self, f: DashboardFilters, by: tuple[str, ...], finance: bool) -> list[dict[str, Any]]:
        df = self.aggregate(f, by).drop(columns=["allocated_store_cost", "delivery_minutes"])
        return to_records(df if finance else df.drop(columns=[c for c in df.columns if c in FINANCE_FIELDS]))

    def heatmap(self, f: DashboardFilters, rows: str, columns: str, metric: str) -> dict[str, Any]:
        df = self.aggregate(f, (rows, columns))
        grid = df.pivot(index=rows, columns=columns, values=metric)
        orders = df.pivot(index=rows, columns=columns, values="orders").reindex_like(grid)
        cols = [c.date().isoformat() if isinstance(c, pd.Timestamp) else c for c in grid.columns.tolist()]
        return {"rows": grid.index.tolist(), "columns": cols, "metric": metric,
                "values": [[None if pd.isna(v) else float(v) for v in r] for r in grid.to_numpy()],
                "orders": [[0 if pd.isna(v) else int(v) for v in r] for r in orders.to_numpy()]}

    def orders(self, f: DashboardFilters, finance: bool, limit: int, offset: int, sort: str, descending: bool) -> dict[str, Any]:
        """The orders behind a number. Sorting accepts listed columns only."""
        self._check(f)
        columns = ["order_id", "created_at_ist", "city", "store_id", "period", "experiment_group", "gmv", "discount", "delivery_fee", "refund_amount",
                   "promised_minutes", "delivered_minutes", "on_time"]
        if finance:
            columns += ["net_revenue", "rider_cost", "packaging_cost", "night_store_cost_allocated", "contribution_margin"]
        if sort not in columns:
            raise NotFoundError(f"Cannot sort by '{sort}'", details={"allowed": columns})
        where, params = order_conditions(f)
        rows = self.warehouse.records(f"select {', '.join(columns)} from analytics.mart_order_360 where {where} "
                                      f"order by {sort} {'desc' if descending else 'asc'}, order_id limit ? offset ?", [*params, limit, offset])
        total = self.warehouse.one(f"select count(*) as n from analytics.mart_order_360 where {where}", params)["n"]
        return {"columns": columns, "rows": rows, "total": total, "limit": limit, "offset": offset}
