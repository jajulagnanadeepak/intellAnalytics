"""Randomised free-delivery experiment: validity checks, treatment effects and novelty analysis.

Principles
* Intention to treat: every assigned user is in the denominator, whether or not they ordered.
* The user is the unit of randomisation, so all tests and resampling are by user, never by order.
* Metrics computed only on people who ordered (order frequency of buyers, AOV) compare self-selected
  groups. They are reported as descriptive, not causal.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.analytics import statistics as st
from app.core.cache import cached_analysis
from app.services.analytics.base import AnalyticsService

LAUNCH_WEEK, LAST_WEEK = 9, 16
WEEKS = list(range(LAUNCH_WEEK, LAST_WEEK + 1))

_USERS_SQL = """
with o as (
    select f.*, coalesce(f.contribution_margin, 0) as cm from analytics.fact_order_contribution f
)
select
    a.customer_id, a.experiment_group = 'free_delivery' as treated, c.city_name,
    date_diff('day', c.signup_date, date '2026-09-28') as tenure_days,
    count(o.order_id) filter (where not o.is_since_launch) as pre_orders,
    coalesce(sum(o.gmv) filter (where not o.is_since_launch), 0) as pre_gmv,
    count(o.order_id) filter (where o.is_night and o.is_since_launch) as night_orders,
    count(distinct o.date_key) filter (where o.is_night and o.is_since_launch) as active_nights,
    coalesce(sum(o.gmv) filter (where o.is_night and o.is_since_launch), 0) as night_gmv,
    coalesce(sum(o.net_revenue) filter (where o.is_night and o.is_since_launch), 0) as night_net_revenue,
    coalesce(sum(o.variable_margin) filter (where o.is_night and o.is_since_launch), 0) as night_variable_margin,
    coalesce(sum(o.cm) filter (where o.is_night and o.is_since_launch), 0) as night_loaded_margin,
    count(o.order_id) filter (where not o.is_night and o.is_since_launch) as day_orders,
    coalesce(sum(o.variable_margin) filter (where not o.is_night and o.is_since_launch), 0) as day_variable_margin
from analytics.fact_experiment_assignments a
join analytics.dim_customers c using (customer_id)
left join o on o.customer_id = a.customer_id
group by all
order by a.customer_id
"""

_WEEKLY_SQL = """
select f.customer_id, f.study_week, count(*) as orders, sum(f.gmv) as gmv, sum(f.net_revenue) as net_revenue,
       sum(f.variable_margin) as variable_margin, sum(f.contribution_margin) as loaded_margin
from analytics.fact_order_contribution f
where f.is_night and f.is_since_launch
group by 1, 2
"""


class ExperimentAnalysisService(AnalyticsService):
    """Free delivery (treatment, fee 0 INR at night) vs control (fee 25 INR at night)."""

    # ------------------------------------------------------------------ data
    @cached_analysis
    def users(self) -> pd.DataFrame:
        """One row per assigned user, including users who never ordered."""
        return self.warehouse.df(_USERS_SQL)

    def _rng(self, salt: int) -> np.random.Generator:
        return np.random.default_rng([self.settings.analysis_seed, salt])

    def _weekly_arrays(self) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
        """User x week matrices (users in ``users()`` order; zero where a user did not order)."""
        users = self.users()
        w = self.warehouse.df(_WEEKLY_SQL)
        pos = pd.Series(np.arange(len(users)), index=users["customer_id"])
        r, c = pos[w["customer_id"]].to_numpy(), w["study_week"].to_numpy() - LAUNCH_WEEK
        out = {}
        for col in ("orders", "gmv", "net_revenue", "variable_margin", "loaded_margin"):
            m = np.zeros((len(users), len(WEEKS)))
            m[r, c] = w[col].to_numpy(dtype=float)
            out[col] = m
        return users, out

    # ------------------------------------------------------------------ validity
    @cached_analysis
    def validation(self) -> dict[str, Any]:
        """Is the randomisation sound? Run and read this before the results."""
        u = self.users()
        t, c = u[u["treated"]], u[~u["treated"]]
        integrity = self.warehouse.one("""
            select (select count(*) from analytics.dim_customers) as customers,
                   (select count(*) from analytics.fact_experiment_assignments) as assignments,
                   (select count(distinct customer_id) from analytics.fact_experiment_assignments) as distinct_assigned_users,
                   (select count(*) from analytics.dim_customers where experiment_group is null) as customers_without_assignment,
                   (select count(*) from (select customer_id from analytics.fact_experiment_assignments
                                          group by 1 having count(distinct experiment_group) > 1)) as users_in_both_groups,
                   (select min(assigned_date) from analytics.fact_experiment_assignments) as first_assigned,
                   (select max(assigned_date) from analytics.fact_experiment_assignments) as last_assigned,
                   (select max(signup_date) from analytics.dim_customers) as last_signup,
                   (select count(distinct night_date) from analytics.fact_store_night_costs) as observation_nights""")
        fees = self.warehouse.records("""
            select a.experiment_group, case when o.is_night then 'night' else 'day' end as period, o.delivery_fee, count(*) as orders
            from analytics.fact_orders o join analytics.fact_experiment_assignments a using (customer_id)
            where o.is_delivered and o.is_since_launch group by all order by 1, 2, 3""")
        contaminated = sum(r["orders"] for r in fees if r["period"] == "night"
                           and r["delivery_fee"] != (0 if r["experiment_group"] == "free_delivery" else 25))
        promo = self.warehouse.records("""
            select a.experiment_group, count(*) as night_orders, 100.0 * count(*) filter (where o.has_promo) / count(*) as promo_share_pct,
                   sum(o.discount) / count(*) as discount_per_order
            from analytics.fact_orders o join analytics.fact_experiment_assignments a using (customer_id)
            where o.is_delivered and o.is_since_launch and o.is_night group by 1 order by 1""")

        balance = []
        for name, col in (("Orders in the 8 weeks before launch", u["pre_orders"]), ("GMV in the 8 weeks before launch", u["pre_gmv"]),
                          ("Ordered before launch (share)", (u["pre_orders"] > 0).astype(float)), ("Days since signup", u["tenure_days"]),
                          *((f"City = {city} (share)", (u["city_name"] == city).astype(float)) for city in sorted(u["city_name"].unique()))):
            a, b = col[u["treated"]].to_numpy(float), col[~u["treated"]].to_numpy(float)
            balance.append({"characteristic": name, "treatment": float(a.mean()), "control": float(b.mean()),
                            "standardised_difference": st.cohens_d(a, b), "p_value": st.welch_test(a, b)})
        city = pd.crosstab(u["city_name"], u["treated"])
        city_p = float(stats.chi2_contingency(city.to_numpy()).pvalue)
        srm = st.sample_ratio_mismatch(len(t), len(c))
        nominal = [b["characteristic"] for b in balance if b["p_value"] < 0.05]
        max_smd = max(abs(b["standardised_difference"]) for b in balance)
        checks = [
            {"check": "Sample ratio matches 50/50", "passed": not srm["mismatch_detected"], "detail": f"chi-square p = {srm['p_value']:.3f}"},
            {"check": "Pre-experiment balance", "passed": max_smd < 0.1, "detail": f"largest standardised difference {max_smd:.3f} (limit 0.1)"},
            {"check": "City mix independent of group", "passed": city_p > 0.001, "detail": f"chi-square p = {city_p:.3f}"},
            {"check": "No missing assignments", "passed": integrity["customers_without_assignment"] == 0,
             "detail": f"{integrity['customers_without_assignment']} customers without a group"},
            {"check": "No user in both groups", "passed": integrity["users_in_both_groups"] == 0, "detail": f"{integrity['users_in_both_groups']} users"},
            {"check": "Fee charged matches the group", "passed": contaminated == 0, "detail": f"{contaminated} night orders with the other group's fee"},
            {"check": "Equal observation window", "passed": integrity["first_assigned"] == integrity["last_assigned"]
             and integrity["last_signup"] < integrity["first_assigned"],
             "detail": f"all users assigned {integrity['first_assigned']} and observed for {integrity['observation_nights']} nights"},
        ]
        return {"valid": all(k["passed"] for k in checks), "checks": checks, "sample_ratio": srm, "integrity": integrity, "balance": balance,
                "balance_note": (f"Nominally different at p < 0.05: {', '.join(nominal) or 'none'}. With 42,000 users even trivial gaps reach a low p-value, "
                                 "so balance is judged on the standardised difference; the effects are also re-estimated with these variables controlled."),
                "city_by_group": [{"city": i, "control": int(r[False]), "treatment": int(r[True])} for i, r in city.iterrows()],
                "fees_by_group": fees, "promo_use_at_night": promo}

    # ------------------------------------------------------------------ effects
    @cached_analysis
    def treatment_effects(self) -> dict[str, Any]:
        """Effects over the full 8-week window, with intervals, tests and effect sizes."""
        u = self.users()
        mask = u["treated"].to_numpy()
        n_t, n_c = int(mask.sum()), int((~mask).sum())
        u = u.assign(converted=(u["night_orders"] > 0).astype(float), total_orders=u["night_orders"] + u["day_orders"],
                     total_variable_margin=u["night_variable_margin"] + u["day_variable_margin"])
        cols = ["converted", "night_orders", "active_nights", "night_gmv", "night_net_revenue", "night_variable_margin",
                "night_loaded_margin", "day_orders", "total_orders", "total_variable_margin"]
        x = u[cols].to_numpy(float)
        ix = {c: i for i, c in enumerate(cols)}
        rng = self._rng(1)
        b_t = st.bootstrap_means(x[mask], self.settings.bootstrap_replicates, rng)
        b_c = st.bootstrap_means(x[~mask], self.settings.bootstrap_replicates, rng)
        perm = st.permutation_pvalues(x, mask, self.settings.permutation_replicates, rng)

        def mean_effect(key: str, metric: str, col: str, definition: str, unit: str, primary: bool = True) -> dict[str, Any]:
            a, b, i = x[mask, ix[col]], x[~mask, ix[col]], ix[col]
            diff = a.mean() - b.mean()
            # A percentage lift is meaningless when the control mean is zero or negative (margins can be).
            has_lift = float(np.quantile(b_c[:, i], 0.0005)) > 0
            return {"key": key, "metric": metric, "definition": definition, "unit": unit, "denominator": "all assigned users", "causal": True,
                    "primary": primary, "treatment": a.mean(), "control": b.mean(), "difference": diff,
                    "difference_ci": st.percentile_ci(b_t[:, i] - b_c[:, i]).as_list(),
                    "lift_pct": 100 * (a.mean() / b.mean() - 1) if has_lift else None,
                    "lift_ci_pct": st.percentile_ci(100 * (b_t[:, i] / b_c[:, i] - 1)).as_list() if has_lift else None,
                    "p_value": st.welch_test(a, b), "p_value_permutation": float(perm[i]), "test": "Welch t-test; bootstrap interval; permutation check",
                    "effect_size": st.cohens_d(a, b), "effect_size_name": "Cohen's d",
                    "minimum_detectable_difference": st.minimum_detectable_effect(a, b)}

        def ratio_effect(key: str, metric: str, num: str, den: str, definition: str, unit: str) -> dict[str, Any]:
            i, j = ix[num], ix[den]
            d = st.ratio_delta(x[mask, i], x[mask, j], x[~mask, i], x[~mask, j])
            r_t, r_c = b_t[:, i] / b_t[:, j], b_c[:, i] / b_c[:, j]
            buyers = x[:, j] > 0
            per_user = np.divide(x[:, i], x[:, j], out=np.zeros(len(x)), where=buyers)
            return {"key": key, "metric": metric, "definition": definition, "unit": unit,
                    "denominator": "users or orders observed after treatment", "causal": False, "primary": True,
                    "treatment": d["treatment"], "control": d["control"], "difference": d["difference"],
                    "difference_ci": st.percentile_ci(r_t - r_c).as_list(), "lift_pct": 100 * (d["treatment"] / d["control"] - 1),
                    "lift_ci_pct": st.percentile_ci(100 * (r_t / r_c - 1)).as_list(), "p_value": d["p_value"], "p_value_permutation": None,
                    "test": "User-clustered delta-method z-test; bootstrap interval",
                    "effect_size": st.cohens_d(per_user[mask & buyers], per_user[~mask & buyers]), "effect_size_name": "Cohen's d (buyers)",
                    "minimum_detectable_difference": 2.8016 * d["se"]}

        z = st.two_proportion_test(int(x[mask, 0].sum()), n_t, int(x[~mask, 0].sum()), n_c)
        results = [
            {"key": "conversion", "metric": "Conversion rate", "definition": "users with 1+ delivered night order / assigned users", "unit": "share",
             "denominator": "all assigned users", "causal": True, "primary": True, "treatment": z["treatment"], "control": z["control"],
             "difference": z["difference"], "difference_ci": z["difference_ci"], "lift_pct": z["lift_pct"], "lift_ci_pct": z["lift_ci_pct"],
             "p_value": z["p_value"], "p_value_permutation": float(perm[0]), "test": "Two-proportion z-test; Newcombe interval; permutation check",
             "effect_size": z["cohens_h"], "effect_size_name": "Cohen's h",
             "minimum_detectable_difference": st.minimum_detectable_effect(x[mask, 0], x[~mask, 0])},
            mean_effect("orders_per_user", "Night orders per assigned user", "night_orders", "delivered night orders / assigned users", "orders"),
            ratio_effect("frequency", "Night orders per night customer", "night_orders", "converted",
                         "delivered night orders / users with 1+ night order", "orders"),
            ratio_effect("aov", "Night average order value", "night_gmv", "night_orders", "GMV of delivered night orders / delivered night orders", "INR"),
            mean_effect("net_revenue_per_user", "Night net revenue per assigned user", "night_net_revenue",
                        "(22% x (GMV - discount) + delivery fee) of night orders / assigned users", "INR"),
            mean_effect("margin_per_user", "Night contribution margin per assigned user, before store cost", "night_variable_margin",
                        "(net revenue - rider - packaging) of night orders / assigned users; the fixed store cost is the same with or without the offer", "INR"),
        ]
        secondary = [
            mean_effect("loaded_margin_per_user", "Night contribution margin per assigned user, after allocated store cost", "night_loaded_margin",
                        "as above, minus the store-night cost spread over that store-night's orders / assigned users", "INR", False),
            mean_effect("active_nights_per_user", "Nights with an order per assigned user", "active_nights", "distinct night dates with an order / assigned users", "nights", False),
            mean_effect("day_orders_per_user", "Day orders per assigned user (spill-over)", "day_orders", "delivered day orders since launch / assigned users", "orders", False),
            mean_effect("total_orders_per_user", "All orders per assigned user", "total_orders", "delivered day and night orders since launch / assigned users", "orders", False),
            mean_effect("total_margin_per_user", "Day and night margin per assigned user, before store cost", "total_variable_margin",
                        "(net revenue - rider - packaging) of all orders since launch / assigned users", "INR", False),
        ]
        for r, p in zip(results, st.holm_adjust([r["p_value"] for r in results]), strict=True):
            r["p_value_holm"] = p
            r["significant"] = p < 0.05
        for r in secondary:
            r["p_value_holm"], r["significant"] = None, r["p_value"] < 0.05
        return {"assigned_users": {"treatment": n_t, "control": n_c}, "alpha": 0.05, "results": results, "secondary": secondary,
                "covariate_adjusted": self._covariate_adjusted(u, mask), "incremental_economics": self._incremental(u, mask),
                "seed": self.settings.analysis_seed, "bootstrap_replicates": self.settings.bootstrap_replicates,
                "permutation_replicates": self.settings.permutation_replicates}

    @staticmethod
    def _covariate_adjusted(u: pd.DataFrame, mask: np.ndarray) -> list[dict[str, Any]]:
        """Same effects after regressing out everything known before launch. A robustness check, not a new result.

        It matters because small chance imbalances exist (see ``validation``): if they drove the result, the
        adjusted difference would move.
        """
        x = np.column_stack([u["pre_orders"], u["pre_gmv"], u["pre_orders"] > 0, u["tenure_days"],
                             pd.get_dummies(u["city_name"], drop_first=True)]).astype(float)
        out = []
        for key, col in (("orders_per_user", "night_orders"), ("net_revenue_per_user", "night_net_revenue"), ("margin_per_user", "night_variable_margin")):
            y = u[col].to_numpy(float)
            adj, r2 = st.covariate_adjust(y, x)
            ci = stats.ttest_ind(adj[mask], adj[~mask], equal_var=False).confidence_interval()
            out.append({"key": key, "raw_difference": y[mask].mean() - y[~mask].mean(), "adjusted_difference": adj[mask].mean() - adj[~mask].mean(),
                        "adjusted_ci": [float(ci.low), float(ci.high)], "covariates_r_squared": r2,
                        "covariates": ["pre-launch orders", "pre-launch GMV", "ordered before launch", "days since signup", "city"]})
        return out

    @staticmethod
    def _incremental(u: pd.DataFrame, mask: np.ndarray) -> dict[str, Any]:
        """What the offer bought: extra orders and the margin given up, scaled to the treated group."""
        n_t = int(mask.sum())
        t, c = u[mask], u[~mask]
        extra_orders = n_t * (t["night_orders"].mean() - c["night_orders"].mean())
        extra_margin = n_t * (t["night_variable_margin"].mean() - c["night_variable_margin"].mean())
        return {"treated_users": n_t, "extra_night_orders": extra_orders, "margin_change_inr": extra_margin,
                "margin_change_per_extra_order_inr": extra_margin / extra_orders,
                "fee_waived_inr": 25.0 * float(t["night_orders"].sum()),
                "margin_per_order_treatment": t["night_variable_margin"].sum() / t["night_orders"].sum(),
                "margin_per_order_control": c["night_variable_margin"].sum() / c["night_orders"].sum()}

    # ------------------------------------------------------------------ novelty
    @cached_analysis
    def novelty(self) -> dict[str, Any]:
        """Weekly effects. Control is measured in the same weeks, so shared seasonality cancels in the lift."""
        users, m = self._weekly_arrays()
        mask = users["treated"].to_numpy()
        reps, k = self.settings.bootstrap_replicates, len(WEEKS)
        conv = (m["orders"] > 0).astype(float)
        prior = np.cumsum(m["orders"], axis=1) - m["orders"]
        first = conv * (prior == 0)  # first-ever night order falls in this week
        x = np.hstack([m["orders"], conv, m["variable_margin"], first, m["gmv"]])
        rng = self._rng(2)
        b_t, b_c = st.bootstrap_means(x[mask], reps, rng), st.bootstrap_means(x[~mask], reps, rng)
        mt, mc = x[mask].mean(axis=0), x[~mask].mean(axis=0)
        loaded_t, loaded_c = m["loaded_margin"][mask].mean(axis=0), m["loaded_margin"][~mask].mean(axis=0)
        n_t, n_c = int(mask.sum()), int((~mask).sum())

        weeks = []
        for i, w in enumerate(WEEKS):
            lift = b_t[:, i] / b_c[:, i] - 1
            d = b_t[:, i] - b_c[:, i]
            zt = st.two_proportion_test(int(conv[mask, i].sum()), n_t, int(conv[~mask, i].sum()), n_c)
            weeks.append({
                "study_week": w, "week_since_launch": i + 1,
                "treatment_orders_per_user": mt[i], "control_orders_per_user": mc[i], "difference": mt[i] - mc[i],
                "difference_ci": st.percentile_ci(d).as_list(), "lift_pct": 100 * (mt[i] / mc[i] - 1),
                "lift_ci_pct": [100 * v for v in st.percentile_ci(lift).as_list()],
                "p_value": st.welch_test(m["orders"][mask, i], m["orders"][~mask, i]),
                "treatment_conversion": zt["treatment"], "control_conversion": zt["control"], "conversion_lift_pct": zt["lift_pct"],
                "treatment_aov": mt[4 * k + i] / mt[i], "control_aov": mc[4 * k + i] / mc[i],
                "treatment_margin_per_user": mt[2 * k + i], "control_margin_per_user": mc[2 * k + i],
                "treatment_loaded_margin_per_user": loaded_t[i], "control_loaded_margin_per_user": loaded_c[i],
                "treatment_first_time_share": mt[3 * k + i] / mt[k + i], "control_first_time_share": mc[3 * k + i] / mc[k + i],
            })

        t_axis = np.arange(k) - (k - 1) / 2

        def slope(y: np.ndarray) -> np.ndarray:
            return (y * t_axis).sum(axis=-1) / (t_axis ** 2).sum()

        log_lift = np.log(mt[:k] / mc[:k])
        b_log = np.log(b_t[:, :k] / b_c[:, :k])
        abs_diff, b_abs = mt[:k] - mc[:k], b_t[:, :k] - b_c[:, :k]

        def half(a: np.ndarray, idx: slice) -> np.ndarray:
            return a[..., idx].sum(axis=-1)

        early, late = slice(0, k // 2), slice(k // 2, k)
        e_l = 100 * (half(mt[:k], early) / half(mc[:k], early) - 1)
        l_l = 100 * (half(mt[:k], late) / half(mc[:k], late) - 1)
        b_e = 100 * (half(b_t[:, :k], early) / half(b_c[:, :k], early) - 1)
        b_l = 100 * (half(b_t[:, :k], late) / half(b_c[:, :k], late) - 1)
        slope_ci, abs_ci, change_ci = st.percentile_ci(slope(b_log)), st.percentile_ci(slope(b_abs)), st.percentile_ci(b_l - b_e)
        if slope_ci.high < 0:
            verdict = "declining"
        elif slope_ci.low > 0:
            verdict = "increasing"
        else:
            verdict = "no_clear_trend"
        return {
            "weeks": weeks,
            "trend": {
                "verdict": verdict,
                "log_lift_slope_per_week": float(slope(log_lift)), "log_lift_slope_ci": slope_ci.as_list(),
                "difference_slope_per_week": float(slope(abs_diff)), "difference_slope_ci": abs_ci.as_list(),
                "lift_weeks_1_4_pct": float(e_l), "lift_weeks_1_4_ci": st.percentile_ci(b_e).as_list(),
                "lift_weeks_5_8_pct": float(l_l), "lift_weeks_5_8_ci": st.percentile_ci(b_l).as_list(),
                "change_in_lift_points": float(l_l - e_l), "change_in_lift_ci": change_ci.as_list()},
            "control_trend": {"first_week_orders_per_user": mc[0], "last_week_orders_per_user": mc[k - 1],
                              "change_pct": 100 * (mc[k - 1] / mc[0] - 1)},
            "treatment_trend": {"first_week_orders_per_user": mt[0], "last_week_orders_per_user": mt[k - 1],
                                "change_pct": 100 * (mt[k - 1] / mt[0] - 1)},
            "separating_novelty": [
                "Seasonality: both groups are measured in the same weeks, so anything that affects everyone cancels in the lift.",
                "Sample composition: every week uses the same assigned users as denominator, so the mix of users cannot change.",
                f"Buyer mix: weekly buyers do shift from new to returning customers, but in both groups. In the last week {100 * weeks[-1]['treatment_first_time_share']:.0f}% of "
                f"treatment buyers and {100 * weeks[-1]['control_first_time_share']:.0f}% of control buyers were first-time night customers.",
            ],
        }
