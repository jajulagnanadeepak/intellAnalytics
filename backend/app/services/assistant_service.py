"""Natural-language questions over the warehouse.

Two engines:

* verified: known questions are answered by the tested analytical services. Works without a language model.
* language model: writes one SELECT, which passes the SQL guard before it runs. A second call explains the result, and every number in
  that text must occur in the result; otherwise the text is dropped and only the table is shown.

Anything else gets a clear "cannot answer", never a guess.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.analytics import sql_guard
from app.analytics.glossary import BY_KEY
from app.analytics.warehouse import AnalyticsWarehouse, clean_value
from app.core.exceptions import LanguageModelError, QueryFailedError, UnsafeQueryError
from app.schemas.analytics import ScenarioInputs
from app.schemas.platform import AssistantAnswer, Citation, SqlEvidence
from app.services.analytics import (
    BusinessInsightsService,
    CustomerRetentionService,
    ExperimentAnalysisService,
    ForecastingService,
    OrderAnalyticsService,
    ScenarioSimulationService,
    UnitEconomicsService,
)
from app.services.analytics.insights import inr, signed_pct
from app.services.llm_client import LanguageModel

SUGGESTIONS: tuple[tuple[str, str], ...] = (  # (area, question)
    ("finance", "Why are night orders losing money?"), ("finance", "Which city has the worst night profitability?"),
    ("finance", "What happens if rider costs increase by 10%?"), ("customers", "Are night customers also ordering during daytime?"),
    ("experiment", "Did free delivery increase order frequency?"), ("overview", "Which weeks experienced a demand decline?"),
    ("reports", "What should the CFO decide?"), ("forecast", "What is the night demand forecast?"), ("overview", "What is the on-time delivery percentage?"),
    ("customers", "What is the night repeat rate?"),
)
WEEKLY_NIGHT_SQL = """select study_week, count(*) as night_orders,
       100.0 * count(*) / lag(count(*)) over (order by study_week) - 100 as change_pct
from analytics.mart_order_360
where is_night
group by study_week
order by study_week"""
_IDENTIFIERS = {"customer_id", "order_id", "rider_id", "refund_id"}


def _has(*patterns: str) -> Callable[[str], bool]:
    compiled = [re.compile(p) for p in patterns]
    return lambda q: all(p.search(q) for p in compiled)


@dataclass(frozen=True)
class Intent:
    area: str
    matches: Callable[[str], bool]
    handler: str
    argument: int | None = None


INTENTS: tuple[Intent, ...] = (
    Intent("finance", _has(r"\b(rider|packaging|store|demand|orders?|volume)\b", r"\b(increase|rise|grow|go up|goes up|higher|decrease|drop|fall|go down|goes down|lower)", r"\d+(\.\d+)?\s*(%|percent)"), "_cost_change"),
    Intent("reports", _has(r"\b(cfo|decide|decision|recommend\w*|what should)\b"), "_decision"),
    Intent("finance", _has(r"\bnight\b", r"\b(los\w+|unprofitable|negative|margin.positive|profitable|make money|making money)\b", r"^(why|are|is|do|does)\b"), "_why_loss"),
    Intent("finance", _has(r"\b(city|cities)\b", r"\b(worst|lowest|most negative|least profitable|loses? most)\b", r"\b(profit\w*|margin|los\w+)"), "_question", 7),
    Intent("customers", _has(r"\bnight\b", r"\b(customers?|users?|people)\b", r"\b(day|daytime)\b"), "_daytime"),
    Intent("experiment", _has(r"\bfree.?delivery\b|\bexperiment\b"), "_experiment"),
    Intent("overview", _has(r"\b(week|weeks|when)\b", r"\b(declin\w*|drop\w*|fall|fell|decreas\w*)\b"), "_weekly_decline"),
    Intent("forecast", _has(r"\b(forecast|predict\w*|expected demand|next (four|4) weeks|next month)\b"), "_forecast"),
    Intent("finance", _has(r"\b(contribution )?margin per order\b"), "_question", 6),
    Intent("overview", _has(r"\brefund\w*\b", r"\b(rate|percent\w*|share)\b"), "_question", 9),
    Intent("overview", _has(r"\bon.?time\b"), "_question", 5),
    Intent("overview", _has(r"\b(average order value|aov|basket)\b"), "_question", 4),
    Intent("customers", _has(r"\brepeat\b"), "_question", 8),
    Intent("overview", _has(r"\b(share|percent\w*)\b", r"\bnight orders?\b"), "_question", 3),
    Intent("overview", _has(r"\bnet gmv\b", r"\bcit(y|ies)\b"), "_question", 2),
    Intent("overview", _has(r"\bhow many\b", r"\bdelivered orders\b"), "_question", 1),
    Intent("data", _has(r"\bduplicate\w*\b"), "_question", 10),
    Intent("data", _has(r"\butc\b"), "_question", 11),
)
# A detail the verified answers do not break down by. Such questions need a specific query.
_SPECIFIC = re.compile(r"\b(bengaluru|bangalore|mumbai|bombay|gurugram|gurgaon|hyderabad|s(ben|mum|gur|hyd)\d\d|week \d+|(january|february|march|april|may|june|july|august|september|october|november|december)"
                       r"|monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekends?|\d{4}-\d\d-\d\d|\d{1,2} ?(am|pm)|per store|by store|promo\w*|before launch)\b")


def _cite(*keys: str) -> list[Citation]:
    return [Citation(metric=BY_KEY[k].name, definition=BY_KEY[k].definition, source=BY_KEY[k].source) for k in keys]


class AssistantService:
    def __init__(self, warehouse: AnalyticsWarehouse, areas: set[str], model: LanguageModel | None = None) -> None:
        self.w, self.areas, self.finance = warehouse, areas, "finance" in areas
        self.model = model or (LanguageModel(warehouse.settings) if warehouse.settings.llm_enabled else None)

    def suggestions(self) -> list[str]:
        return [q for area, q in SUGGESTIONS if area in self.areas]

    # ------------------------------------------------------------------ routing
    def ask(self, question: str) -> AssistantAnswer:
        text = re.sub(r"\s+", " ", question.strip().lower()).rstrip("?!. ")
        if not _SPECIFIC.search(text):
            for intent in INTENTS:
                if intent.matches(text):
                    if intent.area not in self.areas:
                        return AssistantAnswer(status="refused", engine="none", answer="Your role does not include the data needed for this question.", suggestions=self.suggestions())
                    handler = getattr(self, intent.handler)
                    answer = handler(intent.argument) if intent.argument else handler(text)
                    if answer:
                        return answer
        if self.model is None:
            return AssistantAnswer(status="unsupported", engine="none", suggestions=self.suggestions(),
                                   answer="I cannot answer this one. No language model is connected, so I can only answer the questions below and close variants of them. "
                                          "The SQL Explorer can answer anything the data holds.")
        return self._ask_model(question)

    # ------------------------------------------------------------------ verified answers
    def _sql(self, title: str, sql: str) -> SqlEvidence:
        r = sql_guard.run(self.w, sql, finance=self.finance, max_rows=100)
        return SqlEvidence(title=title, sql=r.sql, columns=r.columns, rows=r.rows, truncated=r.truncated)

    def _book(self, qid: int) -> SqlEvidence:
        """Evidence from the answer book, executed from the published SQL file."""
        svc = OrderAnalyticsService(self.w)
        rows = clean_value(svc.question_rows(qid))
        return SqlEvidence(title=f"Business question {qid}", sql=svc.question_sql(qid), columns=list(rows[0]), rows=rows)

    def _question(self, qid: int) -> AssistantAnswer:
        q = BusinessInsightsService(self.w).question(qid)
        return AssistantAnswer(status="answered", engine="verified", answer=q["answer"] + ".", facts=[q["calculation"]], interpretation=[q["interpretation"]],
                               calculation=[f"Definition: {q['metric_definition']}", f"Numerator: {q['numerator']}. Denominator: {q['denominator']}."], evidence=[self._book(qid)],
                               citations=[Citation(metric=q["question"], definition=q["metric_definition"], source=", ".join(q["data_source"]))])

    def _why_loss(self, _: str) -> AssistantAnswer:
        s = UnitEconomicsService(self.w).summary()
        n, d = s["periods"]["night"], s["periods"]["day"]
        return AssistantAnswer(
            status="answered", engine="verified",
            answer=f"Too few orders per store. A night order earns {inr(n['variable_margin_per_order'])} before store cost, but the store costs {inr(n['night_store_cost_per_order'])} per order. "
                   f"That leaves {inr(n['contribution_margin_per_order'])}.",
            facts=[f"A night store gets {s['actual_orders_per_store_night']:.1f} orders per night and needs {s['break_even_orders_per_store_night']:.1f} to break even.",
                   f"Riders cost {inr(n['rider_cost'] / n['orders'])} per night order against {inr(d['rider_cost'] / d['orders'])} by day.",
                   f"The average basket is {inr(n['gmv'] / n['orders'])} at night against {inr(d['gmv'] / d['orders'])} by day.",
                   f"Night customers pay {inr(n['delivery_fee'] / n['orders'])} delivery fee on average, because half of them ride free. Day customers pay {inr(d['delivery_fee'] / d['orders'])}."],
            interpretation=["The store cost is fixed, so more orders per store or fewer open stores would help most.", "Free delivery deepens the loss: it removes a fee of INR 25 per order."],
            calculation=[f"({n['net_revenue']:,.0f} net revenue - {n['rider_cost']:,.0f} rider - {n['packaging_cost']:,.0f} packaging - {n['night_store_cost']:,.0f} store) / {n['orders']:,} orders"],
            evidence=[self._book(6)], citations=_cite("contribution_margin", "net_revenue", "store_cost"))

    def _cost_change(self, text: str) -> AssistantAnswer | None:
        pct = float(re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", text).group(1))
        if re.search(r"\b(decrease|drop|fall|go down|goes down|lower)", text):
            pct = -pct
        fields = [(r"\brider\b", "rider_cost_change_pct", "rider cost"), (r"\bpackaging\b", "packaging_cost_change_pct", "packaging cost"),
                  (r"\bstore (operating )?costs?\b", "store_cost_change_pct", "night store cost"), (r"\b(demand|orders?|volume)\b", "night_demand_change_pct", "night demand")]
        hits = [(f, label) for p, f, label in fields if re.search(p, text)]
        if len(hits) != 1 or abs(pct) > 100:
            return None  # several levers or an implausible size: not safe to guess
        field, label = hits[0]
        r = ScenarioSimulationService(self.w).simulate(ScenarioInputs(**{field: pct}))
        obs, new = r["observed"], r["projected"]
        return AssistantAnswer(
            status="answered", engine="verified",
            answer=f"If {label} changes by {pct:+g}%, the night margin goes from {inr(obs['contribution_margin'], 0)} to {inr(new['contribution_margin'], 0)} over the observed eight weeks "
                   f"({'+' if r['change_in_contribution_margin'] >= 0 else '-'}{inr(abs(r['change_in_contribution_margin']), 0)}).",
            facts=[f"Observed margin per night order: {inr(obs['contribution_margin_per_order'])}."],
            interpretation=[f"Modelled margin per night order: {inr(new['contribution_margin_per_order'])}." if new["contribution_margin_per_order"] is not None else "No orders remain.",
                            f"Break-even would need {new['break_even']['orders_per_store_night']:.1f} orders per store and night; the scenario has {new['orders_per_store_night']:.1f}."
                            if new["break_even"]["orders_per_store_night"] else "No order volume would break even, because each order would lose money."],
            calculation=["orders x (22% x basket after discount + fee - rider - packaging) - store-nights x store cost", *r["assumptions"]],
            evidence=[self._book(6)], citations=_cite("contribution_margin"), warnings=["This is a model of night delivery only, not an observation."])

    def _daytime(self, _: str) -> AssistantAnswer:
        c = CustomerRetentionService(self.w)
        s, d = c.summary()["day_purchases_by_night_customers"], c.daytime_comparison()
        low, high = d["matched"]["difference_ci"]
        sql = ("with c as (select customer_id, bool_or(is_night) as night_customer, count(*) filter (where not is_night) as day_orders\n"
               "           from analytics.mart_order_360 where is_since_launch group by customer_id)\n"
               "select night_customer, count(*) as customers_with_orders, count(*) filter (where day_orders > 0) as ordered_by_day, sum(day_orders) as day_orders\nfrom c group by night_customer order by 1 desc")
        return AssistantAnswer(
            status="answered", engine="verified", answer=f"Yes, {s['also_ordered_by_day_pct']:.0f}% of night customers also order by day. But they do not order more by day than comparable customers." if low < 0 < high else
            f"Yes, {s['also_ordered_by_day_pct']:.0f}% of night customers also order by day. {d['answer']}",
            facts=[f"{s['also_ordered_by_day']:,} of {s['night_customers']:,} night customers placed a day order since launch.",
                   f"Night customers placed {d['raw']['day_orders_per_night_customer']:.2f} day orders each, all other customers {d['raw']['day_orders_per_other_customer']:.2f}.",
                   f"Matched on city and earlier orders, the difference is {d['matched']['difference']:+.3f} orders (95% interval {low:.3f} to {high:.3f})."],
            interpretation=["Night delivery neither visibly adds to nor takes from day orders.", d["selection_bias"]], calculation=[d["matched"]["method"]],
            evidence=[self._sql("Night customers and their day orders", sql)], citations=_cite("orders"))

    def _experiment(self, _: str) -> AssistantAnswer:
        e = ExperimentAnalysisService(self.w)
        r, n = {x["key"]: x for x in e.treatment_effects()["results"]}, e.novelty()
        o, f, c, m = r["orders_per_user"], r["frequency"], r["conversion"], r["margin_per_user"]
        facts = [f"Night orders per night customer: {f['treatment']:.2f} against {f['control']:.2f}. This compares buyers only.",
                 f"Users who tried night delivery: {100 * c['treatment']:.1f}% against {100 * c['control']:.1f}%, {'a significant' if c['significant'] else 'no significant'} difference (p = {c['p_value']:.2f}).",
                 f"The lift went from {signed_pct(n['weeks'][0]['lift_pct'])} in week 1 to {signed_pct(n['weeks'][-1]['lift_pct'])} in week 8."]
        if self.finance:
            facts.append(f"Margin per user before store cost changed by {signed_pct(m['lift_pct'])}.")
        return AssistantAnswer(
            status="answered", engine="verified",
            answer=f"{'Yes' if o['significant'] and o['difference'] > 0 else 'Not measurably'}. Free delivery changed night orders per user by {signed_pct(o['lift_pct'])} "
                   f"(95% interval {o['lift_ci_pct'][0]:.1f}% to {o['lift_ci_pct'][1]:.1f}%), but the effect faded.",
            facts=facts, interpretation=["Users were assigned at random, so the difference in orders per user is caused by the offer.", "The fading lift points to a novelty effect."],
            calculation=[f"{o['definition']}; all assigned users count, including those who never ordered", o["test"]], evidence=[self._book(12)],
            citations=[Citation(metric="Night orders per assigned user", definition=o["definition"], source="analytics.fact_experiment_assignments, analytics.fact_orders")])

    def _weekly_decline(self, _: str) -> AssistantAnswer:
        ev = self._sql("Night orders by week", WEEKLY_NIGHT_SQL)
        falls = [r for r in ev.rows if r["change_pct"] is not None and r["change_pct"] < 0]
        noise = 100 * (2 / (sum(r["night_orders"] for r in ev.rows) / len(ev.rows))) ** 0.5
        clear = [r for r in falls if -r["change_pct"] > 1.96 * noise]
        return AssistantAnswer(
            status="answered", engine="verified",
            answer=f"Night orders fell in study weeks {', '.join(str(r['study_week']) for r in falls)} compared with the week before." if falls else "Night orders did not fall in any week.",
            facts=[f"Week {r['study_week']}: {r['night_orders']:,} orders, {r['change_pct']:+.1f}%." for r in falls],
            interpretation=[f"Changes below about {1.96 * noise:.1f}% are within normal chance variation from week to week. "
                            + (f"Beyond that: week {', '.join(str(r['study_week']) for r in clear)}." if clear else "None of the falls is larger than that.")],
            calculation=["Orders of the week / orders of the week before - 1. Night delivery started in study week 9."], evidence=[ev], citations=_cite("orders"))

    def _forecast(self, _: str) -> AssistantAnswer:
        f = ForecastingService(self.w)
        fc, ev = f.forecast(), f.evaluation()
        t = fc["series"][0]
        chosen = next(m for m in ev["models"] if m["model"] == ev["selected_model"])
        return AssistantAnswer(
            status="answered", engine="verified", answer=f"About {t['forecast_28_days']:,.0f} night orders in the next 28 days, against {t['last_28_days_actual']:,.0f} in the last 28. Demand is flat.",
            facts=[f"{s['city']}: {s['forecast_28_days']:,.0f}." for s in fc["series"][1:]],
            interpretation=[f"The model was off by {chosen['rolling_origin']['wape_pct']:.1f}% on later, unseen days (WAPE).", *fc["assumptions"]],
            calculation=[f"Model: {fc['model_label']}. Chosen by {ev['selection_rule']}."], evidence=[self._sql("Night orders by week", WEEKLY_NIGHT_SQL)], citations=_cite("orders"),
            warnings=["This is a forecast, not an observation."])

    def _decision(self, _: str) -> AssistantAnswer:
        s = BusinessInsightsService(self.w).summary()
        return AssistantAnswer(status="answered", engine="verified", answer=" ".join(r["action"] for r in s["recommendations"]), facts=[f["finding"] for f in s["findings"][:4]],
                               interpretation=[r["why"] for r in s["recommendations"]], calculation=["The options come from the scenario model, using the lift measured in the experiment."],
                               evidence=[self._book(6), self._book(7)], citations=_cite("contribution_margin"), warnings=["Recommendations rest on modelled scenarios. See the CFO memo for the risks."])

    # ------------------------------------------------------------------ language model
    def _system_prompt(self) -> str:
        tables = "\n".join(f"{t['table']} -- {t['description']}\n  " + ", ".join(f"{c['name']} {c['type']}" for c in t["columns"]) for t in sql_guard.schema(self.w, finance=self.finance))
        rules = [
            "Write exactly one DuckDB SELECT statement. Use only the tables below, always with the analytics. prefix.",
            "Night = is_night (00:00 up to 04:00 IST). Since launch = is_since_launch (from 2026-09-28). Night delivery starts in study week 9.",
            "Use since-launch data unless the question asks for another period.",
            "Per-assigned-user metrics divide by all users in fact_experiment_assignments, not by users who ordered.",
            "Calculate every figure the answer needs in SQL, including differences and percentages.",
            "Return at most 50 rows and never customer or order identifiers unless asked.",
        ]
        if self.finance:
            rules.append("Contribution margin of night orders = sum(variable_margin) - sum(night_store_cost) from fact_store_night_costs over the same stores and dates.")
        return ("You translate business questions about Zippto, a quick-commerce company, into SQL.\nRules:\n- " + "\n- ".join(rules) + f"\n\nTables:\n{tables}\n\n"
                'Reply with JSON: {"can_answer": true, "title": "...", "sql": "..."}. If the tables cannot answer the question, or it asks for a prediction or an opinion, '
                'reply {"can_answer": false, "reason": "..."}.')

    def _ask_model(self, question: str) -> AssistantAnswer:
        def refuse(message: str, warnings: list[str] | None = None) -> AssistantAnswer:
            return AssistantAnswer(status="refused", engine="language_model", answer=message, warnings=warnings or [], suggestions=self.suggestions())

        try:
            plan = self.model.ask_json(self._system_prompt(), question)
            result = None
            for attempt in range(2):
                if not plan.get("can_answer") or not isinstance(plan.get("sql"), str):
                    return AssistantAnswer(status="unsupported", engine="language_model", answer="The data cannot answer this question.",
                                           interpretation=[str(plan["reason"])[:400]] if plan.get("reason") else [], suggestions=self.suggestions())
                try:
                    result = sql_guard.run(self.w, plan["sql"], finance=self.finance, max_rows=200)
                    break
                except (UnsafeQueryError, QueryFailedError) as exc:
                    if attempt:
                        return refuse("I could not write a valid query for this question, so I am not giving an answer.", [exc.message])
                    plan = self.model.ask_json(self._system_prompt(), f"{question}\n\nYour previous SQL failed.\nSQL: {plan['sql']}\nError: {exc.message} {exc.details.get('error', '')}\nCorrect it.")
        except LanguageModelError as exc:
            return refuse("The language model is not available right now.", [exc.message])

        evidence = SqlEvidence(title=str(plan.get("title") or "Query result")[:120], sql=result.sql, columns=result.columns, rows=result.rows, truncated=result.truncated)
        if not result.rows or all(v is None for r in result.rows for v in r.values()):
            return AssistantAnswer(status="answered", engine="language_model", answer="The query ran but found no matching data.", evidence=[evidence])
        base = AssistantAnswer(status="answered", engine="language_model", answer="Here is the query result.", evidence=[evidence],
                               warnings=["The SQL was written by a language model. Check that it matches your question."],
                               citations=[Citation(metric=evidence.title, definition="Result of the query shown", source=", ".join(self._tables(result.sql)))])
        return self._explain(question, base, evidence)

    @staticmethod
    def _tables(sql: str) -> list[str]:
        return sorted({f"analytics.{t}" for t in re.findall(r"analytics\.(\w+)", sql, re.I) if t.lower() in sql_guard.TABLES})

    def _explain(self, question: str, base: AssistantAnswer, ev: SqlEvidence) -> AssistantAnswer:
        columns = [c for c in ev.columns if c.lower() not in _IDENTIFIERS]
        rows = [{c: r[c] for c in columns} for r in ev.rows[:50]]
        system = ('Explain a query result to a business reader in short, plain sentences. Use only numbers that appear in the rows, rounded if you like. Do not calculate new numbers. '
                  'Put what the rows show in "facts" and any possible reason in "interpretation", worded as a possibility. Never claim a cause. '
                  'Reply with JSON: {"answer": "...", "facts": ["..."], "interpretation": ["..."]}.')
        try:
            text = self.model.ask_json(system, f"Question: {question}\nSQL: {ev.sql}\nRows: {rows}\nMore rows exist: {ev.truncated or len(ev.rows) > 50}")
        except LanguageModelError as exc:
            return base.model_copy(update={"warnings": [*base.warnings, f"No explanation: {exc.message}"]})
        answer = str(text.get("answer") or "")[:1200]
        facts, thoughts = ([str(x)[:400] for x in text.get(k) or [] if isinstance(x, str)][:8] for k in ("facts", "interpretation"))
        unknown = ungrounded_numbers(" ".join([answer, *facts, *thoughts]), rows, question)
        if not answer or unknown:
            note = f"The written explanation was removed because it contained figures that are not in the result ({', '.join(unknown[:5])})." if unknown else "The model gave no explanation."
            return base.model_copy(update={"warnings": [*base.warnings, note]})
        return base.model_copy(update={"answer": answer, "facts": facts, "interpretation": thoughts})


def ungrounded_numbers(text: str, rows: list[dict[str, Any]], question: str = "") -> list[str]:
    """Numbers in a text that neither the rows nor the question contain, allowing for rounding and for thousand/million/lakh/crore wording."""
    pattern = r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?"
    known = [abs(float(v)) for r in rows for v in r.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    for source in [question, *(str(v) for r in rows for v in r.values() if isinstance(v, str))]:
        known += [abs(float(m.replace(",", ""))) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", source)]
    known.append(float(len(rows)))
    bad = []
    for m in re.finditer(pattern + r"(?:\s*(thousand|million|lakh|crore|k|m)\b)?", text, re.I):
        raw = re.match(pattern, m.group(0)).group(0)
        value = abs(float(raw.replace(",", "")))
        scale = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "lakh": 1e5, "crore": 1e7}.get((m.group(1) or "").lower(), 1.0)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        half_step = 0.5 * 10 ** -decimals * scale
        # "about 14,000": trailing zeros mean coarser rounding, accepted up to 1%.
        slack = max(half_step, 0.01 * value * scale) if value >= 1000 and raw.replace(",", "").endswith("00") else half_step
        if not any(abs(value * scale - k) <= slack * 1.0001 for k in known):
            bad.append(raw)
    return bad
