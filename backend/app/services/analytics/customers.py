"""Customer behaviour: repeat rate, segments, cohorts, lifetime and the day-time question."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.analytics import statistics as st
from app.core.cache import cached_analysis
from app.core.exceptions import NotFoundError
from app.services.analytics.base import AnalyticsService
from app.services.analytics.experiment import ExperimentAnalysisService

_SEGMENT_SQL = """
with per_customer as (
    select c.customer_id,
           count(o.order_id) filter (where o.is_night) as night_orders,
           count(o.order_id) filter (where not o.is_night) as day_orders,
           coalesce(sum(o.gmv), 0) as gmv
    from analytics.dim_customers c
    left join analytics.fact_orders o on o.customer_id = c.customer_id and o.is_delivered and o.is_since_launch
    group by 1
)
select case when night_orders > 0 and day_orders > 0 then 'day_and_night'
            when night_orders > 0 then 'night_only'
            when day_orders > 0 then 'day_only' else 'no_orders' end as segment,
       count(*) as customers, sum(night_orders)::bigint as night_orders, sum(day_orders)::bigint as day_orders,
       sum(gmv) as gmv, sum(gmv) / count(*) as gmv_per_customer,
       100.0 * count(*) / sum(count(*)) over () as share_of_customers_pct
from per_customer group by 1 order by customers desc
"""


class CustomerRetentionService(AnalyticsService):
    """Delivered orders only. Each result states its customer denominator."""

    @cached_analysis
    def summary(self) -> dict[str, Any]:
        repeat = self.warehouse.one("""
            with n as (select customer_id, count(*) as k from analytics.fact_orders
                       where is_delivered and is_since_launch and is_night group by 1)
            select count(*) as night_customers, count(*) filter (where k >= 2) as repeat_customers,
                   100.0 * count(*) filter (where k >= 2) / count(*) as repeat_rate_pct, avg(k) as avg_night_orders, max(k) as max_night_orders
            from n""")
        segments = self.warehouse.records(_SEGMENT_SQL)
        by = {s["segment"]: s for s in segments}
        both, only = by.get("day_and_night", {}), by.get("night_only", {})
        night_customers = both.get("customers", 0) + only.get("customers", 0)
        return {
            "night_repeat": repeat, "segments": segments,
            "segment_denominator": "all 42,000 registered customers; orders since launch",
            "day_purchases_by_night_customers": {
                "night_customers": night_customers, "also_ordered_by_day": both.get("customers", 0),
                "also_ordered_by_day_pct": 100 * both.get("customers", 0) / night_customers,
                "day_orders": both.get("day_orders", 0), "day_orders_per_night_customer": both.get("day_orders", 0) / night_customers},
            "lifetime": self.warehouse.one("""
                with l as (select customer_id, count(*) as orders, sum(gmv) - sum(refund_amount) as net_gmv, count(distinct date_key) as active_days,
                                  date_diff('day', min(created_at_ist)::date, max(created_at_ist)::date) as span_days
                           from analytics.fact_orders where is_delivered group by 1)
                select count(*) as customers_with_orders, avg(orders) as avg_orders, median(orders) as median_orders,
                       quantile_cont(orders, 0.9) as p90_orders, avg(net_gmv) as avg_net_gmv, avg(active_days) as avg_active_days,
                       avg(span_days) as avg_days_first_to_last_order from l"""),
            "lifetime_note": "'Lifetime' means the 16 observed weeks. Customers signed up before the data starts, so earlier orders are not visible.",
        }

    @cached_analysis
    def order_frequency(self, period: str = "night") -> dict[str, Any]:
        """Distribution of orders per customer since launch (customers with 1+ order in the period)."""
        where = {"night": "and is_night", "day": "and not is_night", "all": ""}.get(period)
        if where is None:
            raise NotFoundError("Unknown period", details={"allowed": ["night", "day", "all"]})
        rows = self.warehouse.records(f"""
            with k as (select customer_id, count(*) as n from analytics.fact_orders
                       where is_delivered and is_since_launch {where} group by 1)
            select least(n, 10) as orders, case when least(n, 10) = 10 then '10+' else cast(n as varchar) end as label,
                   count(*) as customers, 100.0 * count(*) / sum(count(*)) over () as share_pct, sum(n)::bigint as total_orders
            from k group by 1, 2 order by 1""")
        return {"period": period, "denominator": "Customers with at least one order in the period since launch", "distribution": rows}

    @cached_analysis
    def retention(self, scope: str = "night") -> dict[str, Any]:
        """Weekly cohorts. Cohort = week of the first order in scope; cells beyond the data are null, not zero."""
        if scope not in ("night", "all"):
            raise NotFoundError("Unknown retention scope", details={"allowed": ["night", "all"]})
        where = "and o.is_night and o.is_since_launch" if scope == "night" else ""
        df = self.warehouse.df(f"""
            with w as (select distinct o.customer_id, d.study_week from analytics.fact_orders o join analytics.dim_date d using (date_key)
                       where o.is_delivered {where}),
            f as (select customer_id, min(study_week) as cohort from w group by 1)
            select f.cohort, w.study_week - f.cohort as age, count(*) as customers from w join f using (customer_id) group by 1, 2 order by 1, 2""")
        last = 16
        cohorts, pooled = [], {}
        for cohort, g in df.groupby("cohort"):
            by_age = dict(zip(g["age"], g["customers"], strict=True))
            size = int(by_age[0])
            observed = range(0, last - int(cohort) + 1)
            cohorts.append({"cohort_week": int(cohort), "customers": size,
                            "retained_pct": [100 * int(by_age.get(a, 0)) / size for a in observed]})
            for a in observed:
                num, den = pooled.get(a, (0, 0))
                pooled[a] = (num + int(by_age.get(a, 0)), den + size)
        return {"scope": scope, "definition": "share of the cohort with 1+ order in that later week (not cumulative)",
                "cohorts": cohorts,
                "pooled": [{"weeks_since_first": a, "eligible_customers": d, "retained_pct": 100 * n / d} for a, (n, d) in sorted(pooled.items())],
                "caveat": "For scope 'all', early cohorts are existing customers seen for the first time in the data, not new customers."
                if scope == "all" else "Night delivery started in week 9, so first night orders are fully observed."}

    @cached_analysis
    def new_vs_returning(self) -> dict[str, Any]:
        """Night orders per week, split by whether the customer had ordered at night in an earlier week."""
        rows = self.warehouse.records("""
            with n as (select o.customer_id, d.study_week, count(*) as orders, sum(o.gmv) as gmv
                       from analytics.fact_orders o join analytics.dim_date d using (date_key)
                       where o.is_delivered and o.is_since_launch and o.is_night group by 1, 2),
            f as (select customer_id, min(study_week) as first_week from n group by 1)
            select n.study_week,
                   count(*) filter (where n.study_week = f.first_week) as new_customers,
                   count(*) filter (where n.study_week > f.first_week) as returning_customers,
                   sum(n.orders) filter (where n.study_week = f.first_week)::bigint as orders_new,
                   coalesce(sum(n.orders) filter (where n.study_week > f.first_week), 0)::bigint as orders_returning,
                   100.0 * coalesce(sum(n.orders) filter (where n.study_week > f.first_week), 0) / sum(n.orders) as returning_order_share_pct
            from n join f using (customer_id) group by 1 order by 1""")
        prior = self.warehouse.one("""
            with nc as (select customer_id from analytics.fact_orders where is_delivered and is_since_launch and is_night group by 1),
            pre as (select distinct customer_id from analytics.fact_orders where is_delivered and not is_since_launch)
            select count(*) as night_customers, count(pre.customer_id) as ordered_before_launch,
                   100.0 * count(pre.customer_id) / count(*) as ordered_before_launch_pct
            from nc left join pre using (customer_id)""")
        return {"definition": "new = first week with a night order; returning = night order in an earlier week", "weeks": rows, "night_customers_before_launch": prior}

    @cached_analysis
    def daytime_comparison(self) -> dict[str, Any]:
        """Do night customers also order more by day, compared with suitable customers?

        Three steps, from weakest to strongest evidence:
        1. raw comparison (heavily confounded: active people order more at every hour);
        2. comparison within city x pre-launch order count, which is known before launch;
        3. the experiment, where a coin flip decided who got the night offer.
        """
        u = ExperimentAnalysisService(self.warehouse).users()
        reps = self.settings.bootstrap_replicates
        rng = np.random.default_rng([self.settings.analysis_seed, 3])
        night = (u["night_orders"] > 0).to_numpy()
        day, pre = u["day_orders"].to_numpy(float), u["pre_orders"].to_numpy(float)

        x = np.column_stack([day, pre, day - pre])
        b_n, b_o = st.bootstrap_means(x[night], reps, rng), st.bootstrap_means(x[~night], reps, rng)
        means = {"night": x[night].mean(axis=0), "other": x[~night].mean(axis=0)}

        strata = pd.DataFrame({"stratum": u["city_name"] + "|" + np.minimum(pre, 15).astype(int).astype(str), "night": night, "day": day})
        g = strata.groupby(["stratum", "night"])["day"].agg(["mean", "var", "count"]).unstack("night")
        usable = g[(g[("count", True)] >= 2) & (g[("count", False)] >= 2)]
        w = usable[("count", True)] / usable[("count", True)].sum()
        diff = float((w * (usable[("mean", True)] - usable[("mean", False)])).sum())
        se = float(np.sqrt((w ** 2 * (usable[("var", True)] / usable[("count", True)] + usable[("var", False)] / usable[("count", False)])).sum()))
        base = float((w * usable[("mean", False)]).sum())

        treated = u["treated"].to_numpy()
        b_t, b_c = st.bootstrap_means(day[treated][:, None], reps, rng), st.bootstrap_means(day[~treated][:, None], reps, rng)
        raw_ci = st.percentile_ci(b_n[:, 0] - b_o[:, 0])
        matched_ci = st.Interval(diff - 1.96 * se, diff + 1.96 * se)
        if matched_ci.low > 0:
            answer = "Yes, night customers order more by day than comparable customers."
        elif matched_ci.high < 0:
            answer = "No, night customers order less by day than comparable customers."
        else:
            answer = "No measurable difference: night customers order by day about as often as comparable customers."
        return {
            "question": "Do customers who order at night also order more during the day?",
            "answer": answer,
            "denominator": "all 42,000 assigned customers, split by whether they placed 1+ night order since launch",
            "raw": {"night_customers": int(night.sum()), "other_customers": int((~night).sum()),
                    "day_orders_per_night_customer": means["night"][0], "day_orders_per_other_customer": means["other"][0],
                    "difference": means["night"][0] - means["other"][0], "difference_ci": raw_ci.as_list(),
                    "ratio_pct": 100 * (means["night"][0] / means["other"][0] - 1)},
            "before_launch": {"orders_per_night_customer": means["night"][1], "orders_per_other_customer": means["other"][1],
                              "difference": means["night"][1] - means["other"][1],
                              "difference_ci": st.percentile_ci(b_n[:, 1] - b_o[:, 1]).as_list(),
                              "note": "The gap between the same two groups before night delivery existed. It shows how much is pre-existing habit."},
            "difference_in_differences": {"estimate": means["night"][2] - means["other"][2],
                                          "ci": st.percentile_ci(b_n[:, 2] - b_o[:, 2]).as_list()},
            "matched": {"method": "stratified on city x orders in the 8 weeks before launch, weighted to night customers",
                        "matched_night_customers": int(usable[("count", True)].sum()), "comparison_mean": base, "difference": diff,
                        "difference_ci": matched_ci.as_list(), "difference_pct": 100 * diff / base},
            "experiment": {"effect_on_day_orders_per_user": float(day[treated].mean() - day[~treated].mean()),
                           "effect_ci": st.percentile_ci(b_t[:, 0] - b_c[:, 0]).as_list(),
                           "note": "Effect of the free-delivery offer on day orders, all assigned users. The offer did not measurably raise the number of "
                                   "night customers, so it cannot be used to estimate day orders caused per additional night customer."},
            "selection_bias": "Night customers chose to order at night. People who order often have more chances to order at any hour, so the raw gap "
                              "mixes their general activity with any effect of night delivery. Only the experiment removes that.",
        }
