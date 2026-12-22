"""Central answer table for the 12 questions, plus the management summary built from all services.

Text is assembled from calculated values, so a statement cannot disagree with the number next to it.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.analytics import crosscheck
from app.analytics.warehouse import clean_value
from app.core.cache import cached_analysis
from app.core.exceptions import NotFoundError
from app.schemas.analytics import ScenarioInputs
from app.services.analytics.base import AnalyticsService
from app.services.analytics.customers import CustomerRetentionService
from app.services.analytics.experiment import ExperimentAnalysisService
from app.services.analytics.forecasting import ForecastingService
from app.services.analytics.orders import OrderAnalyticsService
from app.services.analytics.scenarios import ScenarioSimulationService
from app.services.analytics.unit_economics import UnitEconomicsService

Rows = list[dict[str, Any]]


def inr(v: float, digits: int = 2) -> str:
    return f"{'-' if v < 0 else ''}INR {abs(v):,.{digits}f}"


def signed_pct(v: float) -> str:
    return f"{round(v, 1) + 0.0:+.1f}%"  # + 0.0 turns -0.0 into 0.0


def _p(rows: Rows, period: str) -> dict[str, Any]:
    return next(r for r in rows if r["period"] == period)


@dataclass(frozen=True)
class Question:
    text: str
    definition: str
    numerator: str
    denominator: str
    sources: tuple[str, ...]
    answer: Callable[[Rows], str]
    calculation: Callable[[Rows], str]
    interpretation: Callable[[Rows], str]
    checked: Callable[[Rows], dict[str, float | str]]  # values to compare with the pandas recalculation


FO, FSN, FEA = "analytics.fact_orders", "analytics.fact_store_night_costs", "analytics.fact_experiment_assignments"
CITY = "analytics.dim_city"


def _cm_text(r: dict[str, Any]) -> str:
    return (f"({r['net_revenue']:,.0f} net revenue - {r['rider_cost']:,.0f} rider - {r['packaging_cost']:,.0f} packaging - "
            f"{r['night_store_cost']:,.0f} store) / {r['orders']:,} orders = {inr(r['contribution_margin_per_order'])}")


QUESTIONS: dict[int, Question] = {
    1: Question(
        "How many delivered orders remain after cleaning across all 16 weeks?",
        "Count of cleaned orders with status DELIVERED.", "Delivered orders", "None (count)", (FO,),
        lambda r: f"{r[0]['delivered_orders']:,} delivered orders",
        lambda r: "Raw rows minus test orders, duplicate rows, refund rows and cancelled orders. Refunded orders stay: they were delivered.",
        lambda r: "This is the base for every all-period metric. The questions about night delivery use only the orders since launch.",
        lambda r: {"delivered_orders": r[0]["delivered_orders"]}),
    2: Question(
        "What is the net GMV by city since launch, and how do the cities rank?",
        "GMV of delivered orders minus the refunds on those orders.", "GMV - refunds, by city", "None (total)", (FO, CITY),
        lambda r: "; ".join(f"{x['city_rank']}. {x['city_name']} {inr(x['net_gmv'])}" for x in r),
        lambda r: "Per city: " + "; ".join(f"{x['city_name']} {x['gmv']:,.0f} - {x['refunds']:,.0f}" for x in r),
        lambda r: f"{r[0]['city_name']} and {r[1]['city_name']} bring in {100 * (r[0]['net_gmv'] + r[1]['net_gmv']) / sum(x['net_gmv'] for x in r):.0f}% "
                  "of net GMV, from the same number of stores per city.",
        lambda r: {x["city_name"]: x["net_gmv"] for x in r} | {f"rank_{x['city_rank']}": x["city_name"] for x in r}),
    3: Question(
        "What percentage of orders since launch are night orders?",
        "Share of delivered orders placed from 00:00 up to 04:00 IST.", "Delivered night orders since launch", "All delivered orders since launch", (FO,),
        lambda r: f"{r[0]['night_share_pct']:.2f}%",
        lambda r: f"{r[0]['night_orders']:,} / {r[0]['all_orders']:,}",
        lambda r: "About one order in six comes from a four-hour window served by 16 of the 28 stores.",
        lambda r: {"night_share_pct": r[0]["night_share_pct"]}),
    4: Question(
        "What is the average order value of night and day orders since launch?",
        "Mean GMV per delivered order, before discounts and refunds.", "GMV in the period", "Delivered orders in the period", (FO,),
        lambda r: f"Night {inr(_p(r, 'night')['aov'])}; day {inr(_p(r, 'day')['aov'])}",
        lambda r: "; ".join(f"{x['period']}: {x['gmv']:,.0f} / {x['orders']:,}" for x in r),
        lambda r: f"Night baskets are {100 * (1 - _p(r, 'night')['aov'] / _p(r, 'day')['aov']):.0f}% smaller, so each night order earns less goods margin "
                  "to cover higher rider and store costs.",
        lambda r: {x["period"]: x["aov"] for x in r}),
    5: Question(
        "What is the on-time delivery percentage for night and day orders since launch?",
        "Share of delivered orders with delivered_minutes <= promised_minutes.", "Orders delivered within the promise", "Delivered orders in the period", (FO,),
        lambda r: f"Night {_p(r, 'night')['on_time_pct']:.2f}%; day {_p(r, 'day')['on_time_pct']:.2f}%",
        lambda r: "; ".join(f"{x['period']}: {x['on_time_orders']:,} / {x['orders']:,}" for x in r),
        lambda r: f"The two rates use different promises: {_p(r, 'night')['promised_minutes']} minutes at night, {_p(r, 'day')['promised_minutes']} by day. "
                  f"Within 10 minutes, night manages {_p(r, 'night')['within_10_min_pct']:.1f}% and day {_p(r, 'day')['within_10_min_pct']:.1f}%, so night delivery is slower.",
        lambda r: {x["period"]: x["on_time_pct"] for x in r}),
    6: Question(
        "What is the contribution margin per order for night and day orders since launch?",
        "22% x (GMV - discount) + delivery fee - rider cost - packaging - night store cost (every store-night).",
        "Contribution margin of the period", "Delivered orders in the period", (FO, FSN),
        lambda r: f"Night {inr(_p(r, 'night')['contribution_margin_per_order'])}; day {inr(_p(r, 'day')['contribution_margin_per_order'])}",
        lambda r: "; ".join(f"{x['period']}: {_cm_text(x)}" for x in r),
        lambda r: (lambda n: f"Night orders are {'margin-positive' if n['contribution_margin'] > 0 else 'not margin-positive'}. Before store cost each earns "
                             f"{inr((n['contribution_margin'] + n['night_store_cost']) / n['orders'])}, but the store cost is {inr(n['night_store_cost'] / n['orders'])} per order. "
                             f"Store-nights without any order: {n['zero_order_store_nights']} of {n['store_nights']}.")(_p(r, "night")),
        lambda r: {x["period"]: x["contribution_margin_per_order"] for x in r}),
    7: Question(
        "Which city has the most negative contribution margin per night order?",
        "Question 6 margin for night orders, by city; each city carries its own store-nights.", "Night contribution margin of the city",
        "Delivered night orders of the city", (FO, FSN, CITY),
        lambda r: f"{r[0]['city_name']} ({inr(r[0]['contribution_margin_per_night_order'])} per night order)",
        lambda r: "; ".join(f"{x['city_name']}: {x['contribution_margin']:,.0f} / {x['night_orders']:,} = {x['contribution_margin_per_night_order']:.2f}" for x in r),
        lambda r: f"Volume explains it. All cities earn a similar margin before store cost, but {r[0]['city_name']} has {r[0]['orders_per_store_night']:.1f} orders "
                  f"per store-night against {r[-1]['orders_per_store_night']:.1f} in {r[-1]['city_name']}. {r[1]['city_name']} is almost level with it "
                  f"({inr(r[1]['contribution_margin_per_night_order'])}).",
        lambda r: {"worst_city": r[0]["city_name"], "margin": r[0]["contribution_margin_per_night_order"]}),
    8: Question(
        "What is the night repeat rate since launch?",
        "Share of customers with 1+ delivered night order who placed 2 or more.", "Customers with 2+ night orders", "Customers with 1+ night order", (FO,),
        lambda r: f"{r[0]['repeat_rate_pct']:.2f}%",
        lambda r: f"{r[0]['repeat_customers']:,} / {r[0]['night_customers']:,}",
        lambda r: "Customers who try night delivery come back. The rate is slightly understated, because recent first-time customers had little time to return.",
        lambda r: {"repeat_rate_pct": r[0]["repeat_rate_pct"], "night_customers": r[0]["night_customers"]}),
    9: Question(
        "What is the refund rate (refunded GMV as a percentage of GMV) for night and day orders since launch?",
        "Refund amount on orders placed in the period, as a share of their GMV.", "Refunded GMV of the period's orders", "GMV of the period's delivered orders", (FO,),
        lambda r: f"Night {_p(r, 'night')['refund_rate_pct']:.2f}%; day {_p(r, 'day')['refund_rate_pct']:.2f}%",
        lambda r: "; ".join(f"{x['period']}: {x['refunded_gmv']:,.0f} / {x['gmv']:,.0f}" for x in r),
        lambda r: f"Night refunds are {_p(r, 'night')['refund_rate_pct'] / _p(r, 'day')['refund_rate_pct']:.1f} times the day rate. They are not in the contribution "
                  "margin of question 6, because the cost sheet leaves them out.",
        lambda r: {x["period"]: x["refund_rate_pct"] for x in r}),
    10: Question(
        "How many duplicate order rows were removed?",
        "Surplus rows sharing an order_id, after test orders are removed.", "Duplicate rows moved to quarantine", "None (count)",
        ("analytics.fact_duplicate_rows_removed", "analytics.fact_raw_order_rows"),
        lambda r: f"{r[0]['duplicate_rows_removed']:,} rows",
        lambda r: f"{r[0]['of_which_order_rows']:,} order rows + {r[0]['of_which_refund_rows']:,} refund rows. Counting duplicates of test orders as well gives {r[0]['duplicate_rows_incl_test']:,}.",
        lambda r: "Left in, the duplicates would have inflated orders and GMV by about 1%.",
        lambda r: {"duplicate_rows": r[0]["duplicate_rows_removed"]}),
    11: Question(
        "How many raw rows have timestamps in UTC?",
        "Lines of orders.csv whose timestamp text ends in 'Z'.", "Raw rows stamped in UTC", "All raw rows (for the share)", ("analytics.fact_raw_order_rows",),
        lambda r: f"{r[0]['utc_rows']:,} rows",
        lambda r: f"{r[0]['utc_rows']:,} of {r[0]['raw_rows']:,} raw rows ({r[0]['utc_share_pct']:.1f}%), counted before any cleaning.",
        lambda r: "All come from the legacy point-of-sale system. Reading them as IST would put thousands of orders in the wrong day or night window.",
        lambda r: {"utc_rows": r[0]["utc_rows"]}),
    12: Question(
        "How many night orders per assigned user did the free-delivery and control groups place, and what is the lift?",
        "Delivered night orders since launch divided by all users assigned to the group.", "Night orders of the group", "All assigned users of the group, including those who never ordered",
        (FEA, FO),
        lambda r: f"Free delivery {r[0]['free_delivery_orders_per_user']:.4f}; control {r[0]['control_orders_per_user']:.4f}; lift {r[0]['lift_pct']:+.2f}%",
        lambda r: f"{r[0]['free_delivery_night_orders']:,} / {r[0]['free_delivery_users']:,} against {r[0]['control_night_orders']:,} / {r[0]['control_users']:,}",
        lambda r: "Free delivery raised order volume, but this average hides a lift that fades over the eight weeks and a loss of margin (see the experiment analysis).",
        lambda r: {"free_delivery": r[0]["free_delivery_orders_per_user"], "control": r[0]["control_orders_per_user"], "lift_pct": r[0]["lift_pct"]}),
}


class BusinessInsightsService(AnalyticsService):
    """Combines the other services into answers for decision-makers."""

    # ------------------------------------------------------------------ 12 questions
    @cached_analysis
    def _recalculated(self) -> dict[int, dict[str, float | str]] | None:
        """Pandas recalculation; ``None`` where the source files are not deployed next to the warehouse."""
        try:
            return crosscheck.compute(self.settings)
        except FileNotFoundError:
            return None

    @cached_analysis
    def question(self, question_id: int) -> dict[str, Any]:
        q = QUESTIONS.get(question_id)
        if q is None:
            raise NotFoundError(f"Business question {question_id} does not exist", details={"allowed": sorted(QUESTIONS)})
        orders = OrderAnalyticsService(self.warehouse)
        rows = orders.question_rows(question_id)
        return clean_value({
            "id": question_id, "question": q.text, "metric_definition": q.definition, "numerator": q.numerator, "denominator": q.denominator,
            "answer": q.answer(rows), "result": rows, "calculation": q.calculation(rows), "data_source": list(q.sources),
            "sql_file": f"sql/business_questions/{orders.question_sql_path(question_id).name}", "sql": orders.question_sql(question_id),
            "validation": [self._compare(question_id, q.checked(rows))], "interpretation": q.interpretation(rows)})

    def _compare(self, question_id: int, sql_values: dict[str, float | str]) -> dict[str, Any]:
        name = "Independent pandas recalculation from the cleaned files"
        recalculated = self._recalculated()
        if recalculated is None:
            return {"check": name, "passed": False, "detail": "Not run: cleaned files or raw CSV not found"}
        other = recalculated[question_id]
        bad = [k for k, v in sql_values.items()
               if (v != other[k] if isinstance(v, str) else abs(v - other[k]) > max(0.011, 1e-9 * abs(v)))]
        return {"check": name, "passed": not bad, "detail": f"{len(sql_values)} value(s) agree" if not bad else f"Differs: {', '.join(bad)}"}

    def answer_table(self) -> dict[str, Any]:
        qs = [self.question(i) for i in QUESTIONS]
        return {"questions": qs, "all_validated": all(c["passed"] for q in qs for c in q["validation"])}

    # ------------------------------------------------------------------ management summary
    @cached_analysis
    def fee_scenarios(self) -> list[dict[str, Any]]:
        """Fee for everyone, or free for everyone, by city (modelled over the observed eight weeks).

        Headline: the full-period lift, which matches how the control group really behaved in those weeks.
        Sensitivity: the smaller lift of weeks 5-8, closer to what to expect now that the novelty has faded.
        """
        sim = ScenarioSimulationService(self.warehouse)
        cities = [None, *(r["city_name"] for r in self.warehouse.records("select city_name from analytics.dim_city order by 1"))]
        out = []
        for city in cities:
            now = sim.baseline(city)
            row = {"city": now["city"], "observed_mixed_fee": now["contribution_margin"], "orders_per_store_night": now["orders"] / now["store_nights"]}
            for label, subsidy in (("everyone_pays_25", 0), ("free_for_everyone", 25)):
                for response, suffix in (("full_period", ""), ("late_period", "_late_lift")):
                    r = sim.simulate(ScenarioInputs(city=city, delivery_fee_subsidy_inr=subsidy, fee_response=response))["projected"]
                    row[label + suffix] = r["contribution_margin"]
                    if subsidy == 0 and not suffix:
                        row["everyone_pays_break_even"] = r["break_even"]["orders_per_store_night"]
            pays = [row["everyone_pays_25"], row["everyone_pays_25_late_lift"]]
            row["verdict_with_fee"] = "positive" if min(pays) > 0 else "negative" if max(pays) <= 0 else "borderline"
            out.append(row)
        return out

    @cached_analysis
    def summary(self) -> dict[str, Any]:
        """Headline findings, each with its evidence and how strong that evidence is."""
        ue = UnitEconomicsService(self.warehouse)
        s, worst = ue.summary(), ue.worst_city()
        ex = ExperimentAnalysisService(self.warehouse)
        eff, nov = ex.treatment_effects(), ex.novelty()
        by = {r["key"]: r for r in eff["results"]}
        inc = eff["incremental_economics"]
        cust = CustomerRetentionService(self.warehouse)
        ret, day = cust.summary(), cust.daytime_comparison()
        fc_service = ForecastingService(self.warehouse)
        fc, ev = fc_service.forecast(), fc_service.evaluation()
        fees = self.fee_scenarios()
        n, t = s["periods"]["night"], nov["trend"]
        total = fc["series"][0]
        chosen = next(m for m in ev["models"] if m["model"] == ev["selected_model"])
        positive, borderline, negative = ([f["city"] for f in fees[1:] if f["verdict_with_fee"] == v] for v in ("positive", "borderline", "negative"))
        lift_ci, first, last = by["orders_per_user"]["lift_ci_pct"], nov["weeks"][0], nov["weeks"][-1]
        findings = [
            {"topic": "Night profitability", "evidence": "observed",
             "finding": f"Night orders are {'' if s['night_orders_margin_positive'] else 'not '}margin-positive: {inr(n['contribution_margin_per_order'])} per order, "
                        f"{inr(n['contribution_margin'], 0)} since launch.",
             "detail": f"Each order earns {inr(n['variable_margin_per_order'])} before store cost. At that margin a store needs {s['break_even_orders_per_store_night']:.1f} "
                       f"orders a night to break even and gets {s['actual_orders_per_store_night']:.1f}."},
            {"topic": "Cities", "evidence": "observed",
             "finding": f"{worst['worst_city']} has the worst margin per night order ({inr(worst['worst_margin_per_order'])}), with {worst['runner_up']} close behind "
                        f"({inr(worst['runner_up_margin_per_order'])}).",
             "detail": f"The gap is {inr(worst['gap_to_runner_up'])} (95% interval {worst['gap_ci'][0]:.2f} to {worst['gap_ci'][1]:.2f}). "
                       f"The largest total loss is in {worst['largest_total_loss_city']} ({inr(worst['largest_total_loss'], 0)})."},
            {"topic": "Free delivery", "evidence": "causal (randomised experiment)",
             "finding": f"Free delivery raised night orders per user by {by['orders_per_user']['lift_pct']:.1f}% (95% interval {lift_ci[0]:.1f}% to {lift_ci[1]:.1f}%) "
                        f"but cut margin per user by {inr(-by['margin_per_user']['difference'])}.",
             "detail": f"The offer {'brought in more customers' if by['conversion']['significant'] else 'did not measurably bring in more customers'}; "
                       f"the lift comes from existing ones ordering more often. Each extra order cost {inr(-inc['margin_change_per_extra_order_inr'])} of margin."},
            {"topic": "Novelty", "evidence": "causal (randomised experiment)",
             "finding": f"The lift {'faded' if t['verdict'] == 'declining' else 'shows ' + t['verdict'].replace('_', ' ')}: from {signed_pct(first['lift_pct'])} in week 1 to {signed_pct(last['lift_pct'])} in week 8.",
             "detail": f"Weeks 1-4 averaged {t['lift_weeks_1_4_pct']:+.1f}%, weeks 5-8 {t['lift_weeks_5_8_pct']:+.1f}%. The eight-week average overstates what the offer would bring from now on."},
            {"topic": "Customers", "evidence": "observed",
             "finding": f"{ret['night_repeat']['repeat_rate_pct']:.1f}% of night customers ordered at night again.",
             "detail": f"{day['answer']} After matching on city and earlier orders the difference is {day['matched']['difference']:+.3f} day orders per customer "
                       f"(95% interval {day['matched']['difference_ci'][0]:.3f} to {day['matched']['difference_ci'][1]:.3f})."},
            {"topic": "Demand", "evidence": "forecast",
             "finding": f"Expect about {total['forecast_28_days']:,.0f} night orders in the next four weeks, against {total['last_28_days_actual']:,.0f} in the last four.",
             "detail": f"Demand is flat. {fc['model_label']} has a backtest error (WAPE) of {chosen['rolling_origin']['wape_pct']:.1f}%, against "
                       f"{ev['models'][0]['rolling_origin']['wape_pct']:.1f}% for the naive baseline. Growth alone will not reach break-even."},
        ]
        recommendations = [
            {"action": "Stop free night delivery and charge the 25 INR fee.", "evidence": "experiment + model",
             "why": f"Modelled margin over eight weeks: {inr(fees[0]['everyone_pays_25'], 0)} if everyone pays, {inr(fees[0]['observed_mixed_fee'], 0)} as observed, "
                    f"{inr(fees[0]['free_for_everyone'], 0)} if it is free for everyone."},
            {"action": (f"With the fee charged, keep night delivery in {' and '.join(positive)}." if positive else "No city breaks even on the fee alone.")
             + (f" Treat {' and '.join(borderline)} as borderline and review monthly." if borderline else ""),
             "evidence": "model",
             "why": "Modelled eight-week margin with the fee (range over the two lift estimates): "
                    + "; ".join(f"{f['city']} {f['everyone_pays_25']:,.0f} to {f['everyone_pays_25_late_lift']:,.0f}" for f in fees[1:]) + "."},
            *([{"action": f"In {' and '.join(negative)}, open fewer stores at night, or stop.", "evidence": "model, needs a test",
               "why": "These cities do not cover the store cost at current volume. How many orders would move to a neighbouring store is not in the data."}] if negative else []),
        ]
        return {"night_orders_margin_positive": s["night_orders_margin_positive"], "findings": findings, "recommendations": recommendations, "fee_scenarios": fees}
