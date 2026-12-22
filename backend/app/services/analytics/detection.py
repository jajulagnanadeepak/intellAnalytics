"""Automated checks: what changed, where, how much, and how strong the evidence is.

Every check returns an entry, also when it finds nothing, so a clear result is distinguishable from a check that did not run.
Several checks run at once, so a change needs p < 0.01 to be reported.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from app.analytics.statistics import two_proportion_test
from app.core.cache import cached_analysis
from app.services.analytics.base import AnalyticsService
from app.services.analytics.experiment import ExperimentAnalysisService
from app.services.analytics.insights import inr
from app.services.analytics.unit_economics import UnitEconomicsService

ALPHA = 0.01
ON_TIME_TARGET = 80.0  # assumption: the brief sets no target
ANOMALY_Z = 3.5  # usual cut-off for the modified z-score
FIRST_HALF, SECOND_HALF = "weeks 1-4 since launch", "weeks 5-8 since launch"


def _insight(key: str, title: str, severity: str, *, what: str, where: str = "", magnitude: str = "", metrics: list[dict[str, Any]] | None = None,
             explanation: str = "", action: str = "", evidence: str = "observed", evidence_note: str = "", finance: bool = False) -> dict[str, Any]:
    return {"key": key, "title": title, "severity": severity, "what": what, "where": where, "magnitude": magnitude, "metrics": metrics or [],
            "explanation": explanation, "action": action, "evidence": evidence, "evidence_note": evidence_note, "finance": finance}


def _metric(label: str, value: str) -> dict[str, str]:
    return {"label": label, "value": value}


class InsightDetectionService(AnalyticsService):
    """Rules over delivered orders since launch."""

    @cached_analysis
    def _daily(self) -> pd.DataFrame:
        return self.warehouse.df("""
            select date_day, city, period, study_week, count(*) as orders, sum(gmv) as gmv, sum(refund_amount) as refunds,
                   count(*) filter (where refund_amount > 0) as refunded, count(*) filter (where on_time) as on_time,
                   sum(variable_margin) as variable_margin, sum(rider_cost + packaging_cost) as handling_cost, sum(discount) as discount
            from analytics.mart_order_360 group by 1, 2, 3, 4""")

    @cached_analysis
    def _store_cost(self) -> pd.DataFrame:
        return self.warehouse.df("select n.night_date as date_day, c.city_name as city, sum(n.night_store_cost) as store_cost "
                                 "from analytics.fact_store_night_costs n join analytics.dim_city c using (city_id) group by 1, 2")

    @cached_analysis
    def detect(self) -> list[dict[str, Any]]:
        over_time = [("experiment", "Free-delivery effect over time", self._experiment), ("night_demand", "Night demand", self._night_demand), ("refunds", "Refund rate", self._refunds),
                     ("city_margin", "City profitability changes", self._city_margin), ("unit_costs", "Unusual cost increases", self._unit_costs)]
        enough = self._full_history()
        checks = [self._negative_margin(), self._on_time(), *(
            rule() if enough else _insight(key, title, "skipped", what="Not enough data yet. This check compares eight full weeks since launch.", finance=key in ("city_margin", "unit_costs"))
            for key, title, rule in over_time)]
        order = {"critical": 0, "warning": 1, "clear": 2, "skipped": 3}
        return sorted(checks, key=lambda c: order[c["severity"]])

    def _full_history(self) -> bool:
        """Every city has night and day orders in each of the eight weeks."""
        d = self._daily()
        d = d[d["study_week"].between(9, 16)]
        return not d.empty and len(d.groupby(["city", "period", "study_week"])) == d["city"].nunique() * 2 * 8

    # ------------------------------------------------------------------ rules
    def _negative_margin(self) -> dict[str, Any]:
        u = UnitEconomicsService(self.warehouse)
        night = u.summary()["periods"]["night"]
        cities = sorted((r for r in u.by_dimension("city") if r["contribution_margin"] < 0), key=lambda r: r["contribution_margin_per_order"])
        stores = u.by_dimension("store")
        losing = [s for s in stores if s["contribution_margin"] < 0]
        if night["contribution_margin"] >= 0 and not cities:
            return _insight("negative_margin", "Negative contribution margin", "clear", what="Night delivery and every city have a positive margin.", finance=True)
        alloc = u.store_night_allocation()
        need = u.summary()["break_even_orders_per_store_night"]
        return _insight(
            "negative_margin", "Night delivery loses money", "critical", finance=True,
            what=f"Night orders lose {inr(-night['contribution_margin_per_order'])} each after store cost.",
            where=", ".join(f"{c['city']} ({c['contribution_margin_per_order']:.2f} per order)" for c in cities) + f"; {len(losing)} of {len(stores)} night stores",
            magnitude=f"{inr(night['contribution_margin'], 0)} since launch",
            metrics=[_metric("Margin per order before store cost", inr(night["variable_margin_per_order"])), _metric("Store cost per order", inr(night["night_store_cost_per_order"])),
                     _metric("Orders per store-night", f"{alloc['orders_per_store_night']:.1f}"), _metric("Break-even orders per store-night", f"{need:.1f}" if need else "none")],
            explanation="Each order covers its own costs, but there are too few orders per store to cover the fixed store cost.",
            action="Charge the delivery fee, and open fewer stores at night in the cities far below break-even.",
            evidence_note="Direct calculation from orders and the cost sheet.")

    def _experiment(self) -> dict[str, Any]:
        e = ExperimentAnalysisService(self.warehouse)
        n, t = e.novelty(), e.novelty()["trend"]
        if t["verdict"] != "declining":
            return _insight("experiment", "Free-delivery effect over time", "clear", what="The free-delivery lift shows no clear downward trend.", evidence="causal")
        first, last = n["weeks"][0], n["weeks"][-1]
        return _insight(
            "experiment", "The free-delivery effect is wearing off", "warning",
            what=f"The lift in night orders per user fell from {first['lift_pct']:.0f}% in week 1 to {round(last['lift_pct']) + 0:.0f}% in week 8.",
            where="Free-delivery group, all cities", magnitude=f"{t['lift_weeks_1_4_pct']:.1f}% in {FIRST_HALF}, {t['lift_weeks_5_8_pct']:.1f}% in {SECOND_HALF}",
            metrics=[_metric("Change in lift", f"{t['change_in_lift_points']:.1f} points"), _metric("95% interval", f"{t['change_in_lift_ci'][0]:.1f} to {t['change_in_lift_ci'][1]:.1f}"),
                     _metric("Week 8 interval", f"{last['lift_ci_pct'][0]:.1f}% to {last['lift_ci_pct'][1]:.1f}%")],
            explanation="A novelty effect. Both groups are measured in the same weeks, so season cannot explain it.",
            action="Do not plan with the eight-week average. Decide on the late weeks.",
            evidence="causal", evidence_note="Randomised experiment, all assigned users.")

    def _night_demand(self) -> dict[str, Any]:
        d = self._daily()
        d = d[d["period"] == "night"]
        total = d.groupby("date_day")["orders"].sum().sort_index()
        found = {"All cities": self._trend(total)}
        for city, g in d.groupby("city"):
            found[str(city)] = self._trend(g.groupby("date_day")["orders"].sum().sort_index())
        falling = {k: v for k, v in found.items() if v["p"] < ALPHA and v["change"] < 0}
        overall = found["All cities"]
        metrics = [_metric(k, f"{v['change']:+.1f}% over 8 weeks (p = {v['p']:.3f})") for k, v in found.items()]
        if not falling:
            return _insight("night_demand", "Night demand", "clear", what="No significant decline in night orders.", metrics=metrics)
        week = d.groupby("study_week")["orders"].sum()
        return _insight(
            "night_demand", "Night demand has slipped since launch", "warning",
            what=f"Daily night orders fell by about {-overall['change']:.0f}% over the eight weeks." if "All cities" in falling else "Night orders are falling in some cities.",
            where=", ".join(k for k in falling if k != "All cities") or "Spread over all cities; no single city is significant on its own",
            magnitude=f"{week.iloc[0]:,} orders in week 1, {week.iloc[-1]:,} in week 8", metrics=metrics,
            explanation="The fall follows the fading free-delivery lift. Orders of the control group did not fall. Other causes are possible.",
            action="Watch the coming weeks. The forecast expects a flat level from here.",
            evidence="correlation", evidence_note="Trend over time in all orders; the link to the offer is an interpretation.")

    @staticmethod
    def _trend(y: pd.Series) -> dict[str, float]:
        """Poisson trend with overdispersion-corrected p-value; change = fitted last day against first day."""
        x = sm.add_constant(np.linspace(0, 1, len(y)))
        fit = sm.GLM(y.to_numpy(float), x, family=sm.families.Poisson()).fit(scale="X2")
        return {"change": 100 * (float(np.exp(fit.params[1])) - 1), "p": float(fit.pvalues[1])}

    def _halves(self, period: str) -> tuple[pd.DataFrame, pd.DataFrame]:
        d = self._daily()
        d = d[d["period"] == period]
        return d[d["study_week"].between(9, 12)], d[d["study_week"].between(13, 16)]

    def _refunds(self) -> dict[str, Any]:
        metrics, rising = [], []
        for period in ("night", "day"):
            a, b = self._halves(period)
            t = two_proportion_test(int(b["refunded"].sum()), int(b["orders"].sum()), int(a["refunded"].sum()), int(a["orders"].sum()))
            metrics.append(_metric(f"{period.capitalize()}: orders refunded", f"{100 * t['control']:.2f}% to {100 * t['treatment']:.2f}% (p = {t['p_value']:.3f})"))
            if t["p_value"] < ALPHA and t["difference"] > 0:
                rising.append((period, t))
        if not rising:
            return _insight("refunds", "Refund rate", "clear", what=f"No significant increase in refunds from {FIRST_HALF} to {SECOND_HALF}.", metrics=metrics)
        return _insight("refunds", "Refunds are increasing", "warning", what="A larger share of orders is refunded than in the first weeks.",
                        where=" and ".join(p for p, _ in rising), magnitude="; ".join(f"{p}: +{100 * t['difference']:.2f} points" for p, t in rising), metrics=metrics,
                        explanation="The data has no refund reasons, so the cause is unknown.", action="Review refund reasons for the affected period.", evidence="correlation",
                        evidence_note="Comparison of two periods.")

    def _on_time(self) -> dict[str, Any]:
        d = self._daily()
        d = d[d["study_week"] >= 9]
        g = d.groupby(["period", "city"])[["on_time", "orders"]].sum()
        g["pct"] = 100 * g["on_time"] / g["orders"]
        by = d.groupby("period")[["on_time", "orders"]].sum()
        pct = 100 * by["on_time"] / by["orders"]
        metrics = [_metric(f"{p.capitalize()} on time", f"{v:.1f}%") for p, v in pct.items()] + [_metric("Threshold used", f"{ON_TIME_TARGET:.0f}% (assumption)")]
        low = g[g["pct"] < ON_TIME_TARGET].sort_values("pct")
        if low.empty:
            return _insight("on_time", "On-time delivery", "clear", what=f"Every city meets {ON_TIME_TARGET:.0f}% by day and by night.", metrics=metrics)
        return _insight(
            "on_time", "Orders miss the delivery promise", "warning",
            what=f"{100 - pct[low.index[0][0]]:.0f}% of {low.index[0][0]} orders arrive late.",
            where=", ".join(f"{city} {period} ({r.pct:.1f}%)" for (period, city), r in low.iterrows()),
            magnitude=f"{int((low['orders'] - low['on_time']).sum()):,} late orders since launch", metrics=metrics,
            explanation="The day promise is 10 minutes and the average day delivery takes about 9, so ordinary variation is enough to be late.",
            action="Check whether 10 minutes is a promise worth keeping, or add riders in peak hours.", evidence_note="Direct count.")

    def _city_margin(self) -> dict[str, Any]:
        cost = self._store_cost()
        d = self._daily()
        d = d[d["period"] == "night"].merge(cost, on=["date_day", "city"], how="left")
        d["margin"] = d["variable_margin"] - d["store_cost"].fillna(0)
        changed, metrics = [], []
        for city, g in d.groupby("city"):
            a, b = g[g["study_week"] <= 12], g[g["study_week"] > 12]
            p = float(stats.ttest_ind(b["margin"], a["margin"], equal_var=False).pvalue)
            before, after = a["margin"].sum() / a["orders"].sum(), b["margin"].sum() / b["orders"].sum()
            metrics.append(_metric(str(city), f"{before:.2f} to {after:.2f} per order (p = {p:.3f})"))
            if p < ALPHA:
                changed.append((city, before, after))
        if not changed:
            return _insight("city_margin", "City profitability changes", "clear", what=f"No city's daily night margin changed significantly from {FIRST_HALF} to {SECOND_HALF}.",
                            metrics=metrics, finance=True)
        worse = [c for c in changed if c[2] < c[1]]
        return _insight("city_margin", "City profitability has moved", "warning" if worse else "clear", finance=True,
                        what="Night margin per order " + "; ".join(f"{'fell' if a < b else 'rose'} in {c}" for c, b, a in changed) + ".", where=", ".join(str(c[0]) for c in changed),
                        magnitude="; ".join(f"{c}: {b:.2f} to {a:.2f}" for c, b, a in changed), metrics=metrics,
                        explanation="Store cost is fixed, so the margin follows the number of orders.", action="Look at order volume per store in these cities.",
                        evidence="correlation", evidence_note="Comparison of two periods, daily values.")

    def _unit_costs(self) -> dict[str, Any]:
        d = self._daily()
        d = d[d["study_week"] >= 9]
        weekly = d.groupby(["period", "study_week"])[["handling_cost", "discount", "orders"]].sum()
        flagged, metrics = [], []
        for period in ("night", "day"):
            for label, col in (("rider and packaging", "handling_cost"), ("discount", "discount")):
                s = weekly.loc[period][col] / weekly.loc[period]["orders"]
                z = _robust_z(s)
                metrics.append(_metric(f"{period.capitalize()} {label} per order", f"{s.min():.2f} to {s.max():.2f} INR"))
                # A tiny spread makes tiny moves look extreme, so the move must also be worth 5%.
                flagged += [(period, label, int(w), float(s[w])) for w in s.index if z[w] > ANOMALY_Z and s[w] > 1.05 * s.median()]
        if not flagged:
            return _insight("unit_costs", "Unusual cost increases", "clear", what="Cost per order stayed in its normal range in every week.", metrics=metrics, finance=True)
        return _insight("unit_costs", "Unusual cost increase", "warning", what="Cost per order was well above its usual level.",
                        where=", ".join(f"{p} {label}, week {w}" for p, label, w, _ in flagged), magnitude="; ".join(f"{v:.2f} INR" for *_, v in flagged), metrics=metrics,
                        explanation="Rider cost is a fixed rate per hour, so a rise means more orders in expensive hours.", action="Check the hour mix of these weeks.",
                        evidence="correlation", finance=True)

    # ------------------------------------------------------------------ anomalies
    @cached_analysis
    def anomalies(self) -> dict[str, Any]:
        """Days that stand out against their own neighbourhood and weekday."""
        d = self._daily()
        out = []
        for period in ("night", "day"):
            g = d[d["period"] == period].groupby("date_day")[["orders", "refunds", "gmv", "on_time", "handling_cost"]].sum().sort_index()
            series = {"orders": ("Orders", g["orders"], "count", False), "refund_rate": ("Refund rate", 100 * g["refunds"] / g["gmv"], "pct", False),
                      "on_time_pct": ("On-time delivery", 100 * g["on_time"] / g["orders"], "pct", False),
                      "handling_cost": ("Rider and packaging cost per order", g["handling_cost"] / g["orders"], "inr", True)}
            for key, (label, s, unit, finance) in series.items():
                baseline = s.rolling(15, center=True, min_periods=8).median()
                resid = s - baseline
                resid = resid - resid.groupby(resid.index.dayofweek).transform("median")
                z = _robust_z(resid)
                for day in s.index[np.abs(z) > ANOMALY_Z]:
                    out.append({"date": day, "period": period, "metric": key, "label": label, "unit": unit, "value": float(s[day]), "expected": float(s[day] - resid[day]),
                                "z": float(z[day]), "direction": "above" if z[day] > 0 else "below", "finance": finance})
        out.sort(key=lambda a: -abs(a["z"]))
        return {"anomalies": out, "days_checked": int(d["date_day"].nunique()), "series_checked": 8,
                "method": f"Each day is compared with the 15-day median around it, corrected for weekday. Flagged when the robust z-score is beyond {ANOMALY_Z}. "
                          "An anomaly is a prompt to look, not proof of a problem."}


def _robust_z(s: pd.Series) -> pd.Series:
    centred = s - s.median()
    mad = float(centred.abs().median())
    return centred * 0.6745 / mad if mad > 0 else centred * 0
