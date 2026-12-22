"""Auditable contribution margin.

Definition (cost_sheet.json, questions.md):

    net revenue         = 22% x (GMV - discount) + delivery fee
    variable margin     = net revenue - rider cost (by IST hour) - packaging
    contribution margin = variable margin - night store cost

The night store cost is fixed per night-enabled store per night, so every total takes it from
``fact_store_night_costs`` (all store-nights), never from the nights that happened to have orders.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.analytics.statistics import percentile_ci
from app.analytics.warehouse import to_records
from app.core.cache import cached_analysis
from app.core.exceptions import NotFoundError
from app.services.analytics.base import AnalyticsService

_COMPONENTS = """
       count(*) as orders,
       sum(f.gmv) as gmv,
       sum(f.discount) as discount,
       sum(f.goods_margin_before_discount) as goods_margin_before_discount,
       sum(f.discount_margin_cost) as discount_margin_cost,
       sum(f.delivery_fee) as delivery_fee,
       sum(f.net_revenue) as net_revenue,
       sum(f.rider_cost) as rider_cost,
       sum(f.packaging_cost) as packaging_cost,
       sum(f.variable_margin) as variable_margin,
       sum(f.night_store_cost_allocated) as night_store_cost_allocated,
       sum(f.refund_amount) as refund_amount
"""

# dimension -> (key and join for orders, key and join for store-nights)
_DIMENSIONS: dict[str, tuple[str, str, str, str]] = {
    "city": ("c.city_name", "join analytics.dim_city c using (city_id)", "c.city_name", "join analytics.dim_city c using (city_id)"),
    "store": ("f.store_id", "", "n.store_id", ""),
    "week": ("f.study_week", "", "d.study_week", "join analytics.dim_date d on d.date_key = n.night_date_key"),
}
DIMENSIONS = ("city", "store", "week", "hour")
_NUMERIC = ["orders", "gmv", "discount", "goods_margin_before_discount", "discount_margin_cost", "delivery_fee", "net_revenue",
            "rider_cost", "packaging_cost", "variable_margin", "night_store_cost_allocated", "refund_amount"]


def add_margins(df: pd.DataFrame) -> pd.DataFrame:
    """Add margin columns. ``night_store_cost`` must already hold the full cost of the row's scope."""
    df = df.copy()
    df["orders"] = df["orders"].astype("int64")
    orders = df["orders"].where(df["orders"] > 0)
    df["contribution_margin"] = df["variable_margin"] - df["night_store_cost"]
    df["variable_margin_per_order"] = df["variable_margin"] / orders
    df["night_store_cost_per_order"] = df["night_store_cost"] / orders
    df["contribution_margin_per_order"] = df["contribution_margin"] / orders
    df["margin_pct_of_gmv"] = 100 * df["contribution_margin"] / df["gmv"].where(df["gmv"] > 0)
    df["margin_pct_of_net_revenue"] = 100 * df["contribution_margin"] / df["net_revenue"].where(df["net_revenue"] > 0)
    return df


class UnitEconomicsService(AnalyticsService):
    """Contribution margin of delivered orders since launch."""

    @cached_analysis
    def cost_assumptions(self) -> dict[str, Any]:
        """The cost-sheet constants, as they were applied to the orders in the warehouse."""
        sheet = self.warehouse.one("""
            select (select sum(goods_margin_before_discount) / sum(gmv) from analytics.fact_order_contribution) as gross_margin_on_goods,
                   (select max(packaging_cost) from analytics.fact_orders) as packaging_cost_per_order,
                   (select max(night_store_cost) from analytics.fact_store_night_costs) as night_store_cost_per_store_night""")
        rider = self.warehouse.records(
            "select hour_ist, max(rider_cost_per_order) as rider_cost_per_order from analytics.dim_time group by 1 order by 1")
        return {**sheet, "rider_cost_by_hour": rider}

    @cached_analysis
    def store_night_allocation(self) -> dict[str, Any]:
        """How the fixed store cost is spread, and what would be lost by ignoring empty store-nights."""
        r = self.warehouse.one("""
            select count(*) as store_nights, count(distinct store_id) as stores, count(distinct night_date) as nights,
                   count(*) filter (where is_zero_order_night) as zero_order_store_nights,
                   sum(night_store_cost) as total_night_store_cost,
                   coalesce(sum(night_store_cost) filter (where is_zero_order_night), 0) as zero_order_night_store_cost,
                   sum(delivered_night_orders)::bigint as delivered_night_orders,
                   min(delivered_night_orders) as min_orders_per_store_night,
                   median(delivered_night_orders) as median_orders_per_store_night,
                   max(delivered_night_orders) as max_orders_per_store_night
            from analytics.fact_store_night_costs""")
        allocated = self.warehouse.one("select sum(night_store_cost_allocated) as c from analytics.fact_order_contribution")["c"]
        r["cost_allocated_to_orders"] = allocated
        r["reconciliation_difference"] = r["total_night_store_cost"] - allocated - r["zero_order_night_store_cost"]
        r["orders_per_store_night"] = r["delivered_night_orders"] / r["store_nights"]
        r["store_cost_per_night_order"] = r["total_night_store_cost"] / r["delivered_night_orders"]
        r["method"] = ("Total cost = night-enabled stores x nights since launch x cost per store-night. Each store-night's cost is spread "
                       "over its own delivered orders; store-nights without orders keep their full cost, which stays in every total.")
        return r

    def _by_period(self) -> pd.DataFrame:
        df = self.warehouse.df(f"select case when f.is_night then 'night' else 'day' end as period, {_COMPONENTS} "
                               "from analytics.fact_order_contribution f where f.is_since_launch group by f.is_night order by period desc")
        store_cost = self.store_night_allocation()["total_night_store_cost"]
        df["night_store_cost"] = [store_cost if p == "night" else 0.0 for p in df["period"]]
        return df

    @cached_analysis
    def summary(self) -> dict[str, Any]:
        """Night, day and all orders: totals, per-order values and the verdict on night margins."""
        df = self._by_period()
        total = df.drop(columns="period").sum().to_frame().T.assign(period="all")
        rows = {r["period"]: r for r in to_records(add_margins(pd.concat([df, total], ignore_index=True)))}
        night, gm = rows["night"], self.cost_assumptions()["gross_margin_on_goods"]
        unit = night["variable_margin_per_order"]
        alloc = self.store_night_allocation()
        cost_per_store_night = alloc["total_night_store_cost"] / alloc["store_nights"]
        return {
            "definition": "contribution margin = 22% x (GMV - discount) + delivery fee - rider cost - packaging - night store cost",
            "population": "delivered orders since 2026-09-28 00:00 IST; refunds are not part of the cost-sheet definition (see sensitivity)",
            "periods": rows,
            "night_orders_margin_positive": night["contribution_margin"] > 0,
            "night_margin_positive_before_store_cost": unit > 0,
            "break_even_orders_per_store_night": cost_per_store_night / unit if unit > 0 else None,
            "actual_orders_per_store_night": alloc["orders_per_store_night"],
            "sensitivity": self._sensitivity(night, rows["day"], gm),
        }

    @staticmethod
    def _sensitivity(night: dict, day: dict, gm: float) -> list[dict[str, Any]]:
        """Alternative definitions a reader may have in mind, to show whether the conclusion depends on ours."""
        def row(label: str, f) -> dict[str, Any]:
            return {"definition": label, "night_per_order": f(night) / night["orders"], "day_per_order": f(day) / day["orders"]}

        return [
            row("Headline (cost sheet)", lambda p: p["contribution_margin"]),
            row("Headline, less goods margin lost on refunded GMV", lambda p: p["contribution_margin"] - gm * p["refund_amount"]),
            row("Headline, less the full refunded amount", lambda p: p["contribution_margin"] - p["refund_amount"]),
            row("Before night store cost (variable margin)", lambda p: p["variable_margin"]),
            row("NOT USED: all GMV after discount counted as revenue (ignores cost of goods)",
                lambda p: p["gmv"] - p["discount"] - p["rider_cost"] - p["packaging_cost"] - p["night_store_cost"]),
        ]

    @cached_analysis
    def by_dimension(self, dimension: str, period: str = "night") -> list[dict[str, Any]]:
        """Margin by city, store, week or hour for 'night', 'day' or 'all' orders since launch."""
        if dimension not in DIMENSIONS or period not in ("night", "day", "all"):
            raise NotFoundError("Unknown breakdown", details={"dimensions": list(DIMENSIONS), "periods": ["night", "day", "all"]})
        where = {"night": "and f.is_night", "day": "and not f.is_night", "all": ""}[period]
        if dimension == "hour":
            df = self.warehouse.df(f"select f.hour_ist as hour, {_COMPONENTS} from analytics.fact_order_contribution f "
                                   f"where f.is_since_launch {where} group by 1 order by 1")
            # The cost is per night, not per hour: hours carry their orders' share, and the cost of empty
            # store-nights is split evenly over the four night hours so that the hours add up to the total.
            empty = self.store_night_allocation()["zero_order_night_store_cost"] / 4
            df["night_store_cost"] = df["night_store_cost_allocated"] + [empty if h < 4 else 0.0 for h in df["hour"]]
            return to_records(add_margins(df))
        key, join, n_key, n_join = _DIMENSIONS[dimension]
        df = self.warehouse.df(f"select {key} as {dimension}, {_COMPONENTS} from analytics.fact_order_contribution f {join} "
                               f"where f.is_since_launch {where} group by 1")
        if period == "day":
            df["night_store_cost"] = 0.0
        else:
            cost = self.warehouse.df(f"select {n_key} as {dimension}, sum(n.night_store_cost) as night_store_cost, count(*) as store_nights, "
                                     f"count(*) filter (where n.is_zero_order_night) as zero_order_store_nights "
                                     f"from analytics.fact_store_night_costs n {n_join} group by 1")
            # Outer join: a store with cost but no orders must stay in the result.
            df = df.merge(cost, on=dimension, how="outer")
            fill = [*_NUMERIC, "night_store_cost", "store_nights", "zero_order_store_nights"]
            df[fill] = df[fill].fillna(0)
        return to_records(add_margins(df).sort_values(dimension))

    @cached_analysis
    def worst_city(self) -> dict[str, Any]:
        """City with the lowest margin per night order, and how sure the ranking is (whole nights resampled)."""
        df = self.warehouse.df("""
            select c.city_name, n.night_date, sum(n.night_store_cost) as cost, sum(n.delivered_night_orders)::bigint as orders,
                   coalesce(sum(v.variable_margin), 0) as variable_margin
            from analytics.fact_store_night_costs n join analytics.dim_city c using (city_id)
            left join (select store_id, date_key, sum(variable_margin) as variable_margin from analytics.fact_order_contribution
                       where is_night group by 1, 2) v on v.store_id = n.store_id and v.date_key = n.night_date_key
            group by 1, 2""")
        p = df.pivot(index="night_date", columns="city_name").sort_index()
        orders, margin = p["orders"].to_numpy(float), (p["variable_margin"] - p["cost"]).to_numpy(float)
        cities = list(p["orders"].columns)
        per_order = margin.sum(axis=0) / orders.sum(axis=0)
        rank = np.argsort(per_order)
        rng = np.random.default_rng([self.settings.analysis_seed, 4])
        idx = rng.integers(0, len(p), size=(self.settings.bootstrap_replicates, len(p)))
        boot = margin[idx].sum(axis=1) / orders[idx].sum(axis=1)
        gap = percentile_ci(boot[:, rank[1]] - boot[:, rank[0]])
        largest_loss = int(np.argmin(margin.sum(axis=0)))
        return {"worst_city": cities[rank[0]], "worst_margin_per_order": per_order[rank[0]],
                "runner_up": cities[rank[1]], "runner_up_margin_per_order": per_order[rank[1]],
                "gap_to_runner_up": per_order[rank[1]] - per_order[rank[0]], "gap_ci": gap.as_list(),
                "probability_worst_pct": 100 * float((boot.argmin(axis=1) == rank[0]).mean()),
                "largest_total_loss_city": cities[largest_loss], "largest_total_loss": margin.sum(axis=0)[largest_loss]}

    @cached_analysis
    def waterfall(self, period: str = "night", basis: str = "per_order") -> dict[str, Any]:
        """Steps from GMV to contribution margin; the steps add up exactly to the final bar."""
        if period not in ("night", "day", "all") or basis not in ("per_order", "total"):
            raise NotFoundError("Unknown waterfall", details={"periods": ["night", "day", "all"], "basis": ["per_order", "total"]})
        p = self.summary()["periods"][period]
        div = p["orders"] if basis == "per_order" else 1
        steps = [
            ("GMV", p["gmv"], "total"),
            ("Discounts", -p["discount"], "step"),
            ("Cost of goods (78%)", -(p["gmv"] - p["discount"] - p["goods_margin_before_discount"] + p["discount_margin_cost"]), "step"),
            ("Delivery fee", p["delivery_fee"], "step"),
            ("Net revenue", p["net_revenue"], "subtotal"),
            ("Rider cost", -p["rider_cost"], "step"),
            ("Packaging", -p["packaging_cost"], "step"),
            ("Night store cost", -p["night_store_cost"], "step"),
            ("Contribution margin", p["contribution_margin"], "total"),
        ]
        return {"period": period, "basis": basis, "unit": "INR", "orders": p["orders"],
                "steps": [{"label": label, "value": v / div, "kind": k} for label, v, k in steps]}

    @cached_analysis
    def heatmap(self, rows: str = "city", columns: str = "week") -> dict[str, Any]:
        """Contribution margin per night order by city or store (rows) and week or hour (columns)."""
        if rows not in ("city", "store") or columns not in ("week", "hour"):
            raise NotFoundError("Unknown heatmap", details={"rows": ["city", "store"], "columns": ["week", "hour"]})
        row_o = "c.city_name" if rows == "city" else "f.store_id"
        col_o = "f.study_week" if columns == "week" else "f.hour_ist"
        cells = self.warehouse.df(f"select {row_o} as r, {col_o} as c, count(*) as orders, sum(f.variable_margin) as variable_margin, "
                                  "sum(f.night_store_cost_allocated) as allocated from analytics.fact_order_contribution f "
                                  "join analytics.dim_city c using (city_id) where f.is_since_launch and f.is_night group by 1, 2")
        row_n = "c.city_name" if rows == "city" else "n.store_id"
        if columns == "week":
            cost = self.warehouse.df(f"select {row_n} as r, d.study_week as c, sum(n.night_store_cost) as cost from analytics.fact_store_night_costs n "
                                     "join analytics.dim_city c using (city_id) join analytics.dim_date d on d.date_key = n.night_date_key group by 1, 2")
        else:
            cost = self.warehouse.df(f"select {row_n} as r, h.c, sum(n.night_store_cost) filter (where n.is_zero_order_night) / 4 as empty_cost "
                                     "from analytics.fact_store_night_costs n join analytics.dim_city c using (city_id) "
                                     "cross join (select unnest(range(0, 4)) as c) h group by 1, 2")
        df = cells.merge(cost, on=["r", "c"], how="outer").fillna(0)
        full_cost = df["cost"] if columns == "week" else df["allocated"] + df["empty_cost"]
        df["margin"] = (df["variable_margin"] - full_cost) / df["orders"].where(df["orders"] > 0)
        grid = df.pivot(index="r", columns="c", values="margin").sort_index()
        orders = df.pivot(index="r", columns="c", values="orders").reindex_like(grid)
        return {"metric": "contribution margin per night order (INR)", "rows": grid.index.tolist(), "row_dimension": rows,
                "columns": [int(c) for c in grid.columns], "column_dimension": columns,
                "values": [[None if pd.isna(v) else float(v) for v in r] for r in grid.to_numpy()],
                "orders": [[int(v) for v in r] for r in orders.to_numpy()]}
