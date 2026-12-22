"""Report centre: one document model, rendered as JSON (screen), PDF or CSV.

Figures come from the analytical services. Text is assembled from the figures, including the CFO recommendation, so a report
cannot state something the data does not show.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.analytics.warehouse import AnalyticsWarehouse, clean_value
from app.core.config import IST
from app.core.exceptions import NotFoundError
from app.services.analytics import (
    BusinessInsightsService,
    ExperimentAnalysisService,
    ForecastingService,
    UnitEconomicsService,
)
from app.services.analytics.insights import inr, signed_pct

Block = dict[str, Any]
NAVY, BLUE, MUTED, LINE = colors.HexColor("#0b1730"), colors.HexColor("#1b64be"), colors.HexColor("#5b6472"), colors.HexColor("#d9dee7")


def heading(text: str) -> Block:
    return {"type": "heading", "text": text}


def paragraph(text: str) -> Block:
    return {"type": "paragraph", "text": text}


def bullets(items: list[str], numbered: bool = False) -> Block:
    return {"type": "bullets", "items": items, "numbered": numbered}


def table(columns: list[str], rows: list[list[Any]], title: str = "") -> Block:
    return {"type": "table", "title": title, "columns": columns, "rows": clean_value(rows)}


def _num(v: float, digits: int = 0) -> str:
    return f"{v:,.{digits}f}"


class ReportingService:
    """Builds the six reports. ``dq`` supplies the data-quality view, which lives in the metadata database."""

    TITLES = {
        "cfo-memo": ("CFO decision memo", "One page: recommendation, evidence, money, risks, next steps"),
        "answers": ("Answers to the 12 business questions", "Every answer with definition, calculation and validation"),
        "unit-economics": ("Unit economics", "Contribution margin by component, city and week; effect of the delivery fee"),
        "experiment": ("Free-delivery experiment", "Validity checks, treatment effects and the weekly trend"),
        "forecast": ("Night demand forecast", "Next four weeks by city, and model accuracy"),
        "data-quality": ("Data quality", "Ten issues found and fixed, with row counts"),
    }

    def __init__(self, warehouse: AnalyticsWarehouse, dq_issues: Callable[[], dict[str, Any]], dq_score: Callable[[], dict[str, Any]]) -> None:
        self.w, self._dq_issues, self._dq_score = warehouse, dq_issues, dq_score

    def catalogue(self) -> list[dict[str, str]]:
        return [{"key": k, "title": t, "description": d} for k, (t, d) in self.TITLES.items()]

    def build(self, key: str) -> dict[str, Any]:
        if key not in self.TITLES:
            raise NotFoundError(f"Unknown report '{key}'", details={"allowed": list(self.TITLES)})
        blocks, method = getattr(self, "_" + key.replace("-", "_"))()
        refreshed = datetime.fromtimestamp(self.w.path.stat().st_mtime, IST)
        return {"key": key, "title": self.TITLES[key][0], "reporting_period": "3 August to 22 November 2026; since launch = from 28 September 2026, 00:00 IST",
                "data_refreshed_at": refreshed.isoformat(timespec="minutes"), "generated_at": datetime.now(IST).isoformat(timespec="minutes"),
                "methodology": method, "blocks": blocks}

    # ------------------------------------------------------------------ CFO memo
    def _cfo_memo(self) -> tuple[list[Block], str]:
        s = clean_value(BusinessInsightsService(self.w).summary())
        u = clean_value(UnitEconomicsService(self.w).summary())
        e = clean_value(ExperimentAnalysisService(self.w).treatment_effects())
        t = clean_value(ExperimentAnalysisService(self.w).novelty())
        fees = s["fee_scenarios"]
        total, cities = fees[0], fees[1:]
        n, by = u["periods"]["night"], {r["key"]: r for r in e["results"]}
        keep = [c["city"] for c in cities if c["verdict_with_fee"] == "positive"]
        border = [c["city"] for c in cities if c["verdict_with_fee"] == "borderline"]
        close = [c["city"] for c in cities if c["verdict_with_fee"] == "negative"]
        stop_offer = by["margin_per_user"]["significant"] and by["margin_per_user"]["difference"] < 0
        pilot = sum(max(c["everyone_pays_25"], 0) if c["city"] in keep else c["everyone_pays_25"] for c in cities if c["city"] in keep + border)

        parts = []
        if stop_offer:
            parts.append("End free night delivery and charge the INR 25 fee.")
        if keep:
            parts.append(f"Keep night delivery in {' and '.join(keep)}.")
        if border:
            parts.append(f"Continue in {' and '.join(border)} under monthly review, because it only just breaks even.")
        if close:
            parts.append(f"Reduce or pause night stores in {' and '.join(close)}, which lose money even with the fee.")
        if not parts:
            parts.append("Continue night delivery as it is; the data shows no reason to change it.")
        first, last = t["weeks"][0], t["weeks"][-1]
        evidence = [
            f"<b>Night orders lose money.</b> {inr(n['contribution_margin_per_order'])} per order and {inr(n['contribution_margin'], 0)} in eight weeks. Stores get "
            f"{u['actual_orders_per_store_night']:.0f} orders a night and need {u['break_even_orders_per_store_night']:.0f}.",
            f"<b>Free delivery buys orders at a loss.</b> In the randomised test, orders per user rose {by['orders_per_user']['lift_pct']:.0f}% but margin per user fell "
            f"{-by['margin_per_user']['lift_pct']:.0f}%. Each extra order cost {inr(-e['incremental_economics']['margin_change_per_extra_order_inr'], 0)}.",
            f"<b>The effect does not last.</b> The rise in orders went from {first['lift_pct']:.0f}% in week 1 to {round(last['lift_pct']) + 0:.0f}% in week 8.",
        ]
        money = table(["Option, same eight weeks (INR)", "Contribution margin", "Change"], [
            ["Observed: half of the users ride free", _num(total["observed_mixed_fee"]), "–"],
            ["Everyone rides free", _num(total["free_for_everyone"]), f"{total['free_for_everyone'] - total['observed_mixed_fee']:+,.0f}"],
            ["Everyone pays the fee, all cities", _num(total["everyone_pays_25"]), f"{total['everyone_pays_25'] - total['observed_mixed_fee']:+,.0f}"],
            *([[f"Everyone pays, only {', '.join(keep + border)}", _num(pilot), f"{pilot - total['observed_mixed_fee']:+,.0f}"]] if keep + border and close else [])])
        blocks = [
            heading("Recommendation"), paragraph(" ".join(parts)),
            heading("Three strongest pieces of evidence"), bullets(evidence, numbered=True),
            heading("Financial implications"), money,
            paragraph("The first row is observed. The others are modelled from the behaviour of the test's paying group, applied to all users."),
            heading("Risks and uncertainty"),
            bullets([
                "Refunds are not in these margins, because the cost sheet leaves them out. Including them makes night delivery look worse.",
                "One lift is used for all cities. " + (f"{' and '.join(border)} changes sign with small changes in it." if border else ""),
                "Closed stores save their store cost only if that cost really stops. Orders that would move to other stores or to daytime are not modelled.",
                "The test ran for eight weeks. Later behaviour is unknown.",
            ]),
            heading("Next actions"),
            bullets([x for x in (
                "Switch the free-delivery group to the INR 25 fee and watch night orders weekly." if stop_offer else "",
                f"Confirm which store costs stop if night stores in {' and '.join(close)} close, then decide on closures." if close else "",
                f"Set a floor of {fees[0]['everyone_pays_break_even']:.0f} orders per store and night; review stores below it every month." if fees[0].get("everyone_pays_break_even") else "",
                "Test a smaller basket discount or a minimum basket for free delivery before offering it again.") if x], numbered=True),
        ]
        return blocks, "Delivered orders since launch. Margin = 22% x (GMV - discount) + delivery fee - rider - packaging - store cost of all 896 store-nights."

    # ------------------------------------------------------------------ other reports
    def _answers(self) -> tuple[list[Block], str]:
        qs = BusinessInsightsService(self.w).answer_table()["questions"]
        blocks: list[Block] = [table(["#", "Question", "Answer", "Validated"], [[q["id"], q["question"], q["answer"], "yes" if all(c["passed"] for c in q["validation"]) else "no"] for q in qs],
                                     "Answer table")]
        for q in qs:
            blocks += [heading(f"{q['id']}. {q['question']}"), paragraph(f"<b>{escape(q['answer'])}</b>"),
                       bullets([escape(x) for x in (f"Definition: {q['metric_definition']}", f"Numerator: {q['numerator']}. Denominator: {q['denominator']}.", f"Calculation: {q['calculation']}",
                                f"Meaning: {q['interpretation']}", f"Source: {', '.join(q['data_source'])}. Query: {q['sql_file']}.")])]
        return blocks, "Each answer is an SQL query over the cleaned data, recalculated independently in pandas."

    def _unit_economics(self) -> tuple[list[Block], str]:
        u = UnitEconomicsService(self.w)
        s, a = clean_value(u.summary()), clean_value(u.store_night_allocation())
        n, d = s["periods"]["night"], s["periods"]["day"]
        comp = [("GMV", "gmv"), ("Discounts", "discount"), ("Net revenue", "net_revenue"), ("Rider cost", "rider_cost"), ("Packaging", "packaging_cost"),
                ("Night store cost", "night_store_cost"), ("Contribution margin", "contribution_margin")]

        def by(dim: str) -> Block:
            return table([dim.capitalize(), "Orders", "Margin before store cost", "Store cost", "Contribution margin", "Per order"],
                         [[str(r[dim]), _num(r["orders"]), _num(r["variable_margin"]), _num(r["night_store_cost"]), _num(r["contribution_margin"]), _num(r["contribution_margin_per_order"], 2)]
                          for r in clean_value(u.by_dimension(dim))], f"Night orders by {dim} (INR)")

        fees = clean_value(BusinessInsightsService(self.w).fee_scenarios())
        blocks = [
            heading("Are night orders margin-positive?"),
            paragraph(f"<b>{'Yes' if s['night_orders_margin_positive'] else 'No'}.</b> Night: {inr(n['contribution_margin_per_order'])} per order. Day: {inr(d['contribution_margin_per_order'])}. "
                      f"A night store gets {s['actual_orders_per_store_night']:.1f} orders per night and needs {s['break_even_orders_per_store_night']:.1f} to break even."),
            table(["Component (INR)", "Night", "Day", "Night per order", "Day per order"],
                  [[label, _num(n[k]), _num(d[k]), _num(n[k] / n["orders"], 2), _num(d[k] / d["orders"], 2)] for label, k in comp], "Night against day"),
            by("city"), by("store"), by("week"),
            table(["City", "Observed", "Everyone pays INR 25", "Free for everyone", "Margin with the fee"],
                  [[f["city"], _num(f["observed_mixed_fee"]), _num(f["everyone_pays_25"]), _num(f["free_for_everyone"]), f["verdict_with_fee"]] for f in fees], "Effect of the fee, modelled (INR)"),
        ]
        return blocks, f"{s['definition']}. Store cost covers all {a['store_nights']} store-nights ({a['zero_order_store_nights']} without orders). Refunds are excluded, as in the cost sheet."

    def _experiment(self) -> tuple[list[Block], str]:
        e = ExperimentAnalysisService(self.w)
        v, t, nv = (clean_value(x) for x in (e.validation(), e.treatment_effects(), e.novelty()))

        def val(r: dict[str, Any], k: str) -> str:
            return f"{100 * r[k]:.2f}%" if r["unit"] == "share" else _num(r[k], 4 if r["unit"] == "orders" else 2)

        def verdict(r: dict[str, Any]) -> str:
            return "inconclusive" if not r["significant"] else "higher" if r["difference"] > 0 else "lower"

        orders, margin = (next(r for r in t["results"] if r["key"] == k) for k in ("orders_per_user", "margin_per_user"))
        blocks = [
            heading("Result"),
            paragraph(f"Free delivery changed night orders per user by <b>{signed_pct(orders['lift_pct'])}</b> and margin per user before store cost by <b>{signed_pct(margin['lift_pct'])}</b>. "
                      f"The order lift went from {signed_pct(nv['weeks'][0]['lift_pct'])} in week 1 to {signed_pct(nv['weeks'][-1]['lift_pct'])} in week 8."),
            table(["Check", "Passed", "Detail"], [[c["check"], "yes" if c["passed"] else "no", c["detail"]] for c in v["checks"]], "Is the test valid?"),
            table(["Metric", "Free delivery", "Control", "Lift", "Lift 95% interval", "Adjusted p", "Free delivery is"],
                  [[r["metric"], val(r, "treatment"), val(r, "control"), signed_pct(r["lift_pct"]) if r["lift_pct"] is not None else "–",
                    f"{r['lift_ci_pct'][0]:.1f}% to {r['lift_ci_pct'][1]:.1f}%" if r["lift_ci_pct"] else "–", "< 0.0001" if r["p_value_holm"] < 0.0001 else f"{r['p_value_holm']:.4f}", verdict(r)]
                   for r in t["results"]], "Treatment effects"),
            table(["Week", "Free delivery", "Control", "Lift", "95% interval"],
                  [[x["week_since_launch"], _num(x["treatment_orders_per_user"], 4), _num(x["control_orders_per_user"], 4), signed_pct(x["lift_pct"]),
                    f"{x['lift_ci_pct'][0]:.1f}% to {x['lift_ci_pct'][1]:.1f}%"] for x in nv["weeks"]], "Night orders per assigned user by week"),
        ]
        return blocks, (f"All assigned users are counted ({t['assigned_users']['treatment']:,} and {t['assigned_users']['control']:,}). p-values are Holm-adjusted over six metrics; "
                        f"intervals from {t['bootstrap_replicates']:,} bootstrap samples of users. Orders per night customer and average order value compare buyers only and are descriptive.")

    def _forecast(self) -> tuple[list[Block], str]:
        f = ForecastingService(self.w)
        fc, ev = clean_value(f.forecast()), clean_value(f.evaluation())
        blocks = [
            heading("Expected night orders"),
            paragraph(f"About <b>{_num(fc['series'][0]['forecast_28_days'])}</b> orders in the next 28 days, against {_num(fc['series'][0]['last_28_days_actual'])} in the last 28."),
            table(["City", "Last 28 days", "Next 28 days", "Per day", "95% interval, single day"],
                  [[s["city"], _num(s["last_28_days_actual"]), _num(s["forecast_28_days"]), _num(s["points"][0]["forecast"]), f"{s['points'][0]['low_95']:.0f} to {s['points'][0]['high_95']:.0f}"]
                   for s in fc["series"]], "Forecast by city"),
            table(["Model", "MAE", "RMSE", "WAPE", "WAPE, 4-week test"],
                  [[m["label"] + (" (chosen)" if m["model"] == ev["selected_model"] else " (baseline)" if m["is_baseline"] else ""), _num(m["rolling_origin"]["mae"], 1),
                    _num(m["rolling_origin"]["rmse"], 1), f"{m['rolling_origin']['wape_pct']:.2f}%", f"{m['holdout']['wape_pct']:.2f}%"] for m in ev["models"]], "Accuracy on later, unseen days"),
            heading("Assumptions"), bullets([*fc["assumptions"], ev["caveat"]]),
        ]
        return blocks, f"Model: {fc['model_label']}. {fc['interval_method']}"

    def _data_quality(self) -> tuple[list[Block], str]:
        issues, score = clean_value(self._dq_issues()), clean_value(self._dq_score())
        rows = [i if isinstance(i, dict) else i.model_dump() for i in issues["issues"]]
        blocks = [
            heading("Score"),
            paragraph(f"<b>{score['raw']['score']:.1f}</b> before cleaning, <b>{score['cleaned']['score']:.1f}</b> after. {score['checks_passed']} of {score['checks_total']} checks pass."),
            table(["#", "Issue", "Affected", "Fixed", "Removed", "Remaining rows", "Check"],
                  [[i["issue_number"], i["title"], _num(i["affected_records"]), _num(i["records_fixed"]), _num(i["records_removed"]), _num(i["remaining_records"]),
                    "pass" if i["validation_passed"] else "fail"] for i in rows], "Issues investigated"),
            heading("Rules applied"), bullets([f"<b>{escape(i['title'])}.</b> {escape(i['cleaning_rule'])}" for i in rows]),
        ]
        return blocks, "Removed rows are kept in quarantine files. The raw file is never changed."


# ---------------------------------------------------------------------- renderers
def to_csv(report: dict[str, Any]) -> bytes:
    """All tables and text of a report. Cells that a spreadsheet could run as a formula are quoted."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerows([[report["title"]], ["Reporting period", report["reporting_period"]], ["Data refreshed", report["data_refreshed_at"]], ["Method", report["methodology"]]])
    for b in report["blocks"]:
        w.writerow([])
        if b["type"] == "table":
            if b["title"]:
                w.writerow([b["title"]])
            w.writerow(b["columns"])
            w.writerows([[safe_cell(c) for c in r] for r in b["rows"]])
        elif b["type"] == "bullets":
            w.writerows([[safe_cell(plain(i))] for i in b["items"]])
        else:
            w.writerow([safe_cell(plain(b["text"]))])
    return out.getvalue().encode("utf-8-sig")


def plain(text: str) -> str:
    return text.replace("<b>", "").replace("</b>", "").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def safe_cell(v: Any) -> Any:
    """Prevent CSV formula injection while leaving negative numbers alone."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        body = v.replace(",", "").rstrip("%")
        try:
            float(body)
        except ValueError:
            return "'" + v
    return v


def _style(name: str, **kw: Any) -> ParagraphStyle:
    return ParagraphStyle(name, **{"fontName": "Helvetica", "fontSize": 9, "leading": 12.5, "textColor": colors.HexColor("#1d2430"), "alignment": TA_LEFT, **kw})


BODY, CELL = _style("body"), _style("cell", fontSize=7.6, leading=9.4)
HEAD = _style("head", fontSize=7.6, leading=9.4, textColor=colors.white, fontName="Helvetica-Bold")
H1, H2 = _style("h1", fontSize=17, leading=21, fontName="Helvetica-Bold", textColor=NAVY), _style("h2", fontSize=10.5, leading=14, fontName="Helvetica-Bold", textColor=BLUE, spaceBefore=7, spaceAfter=2)
SMALL = _style("small", fontSize=7.4, leading=9.6, textColor=MUTED)


def _pdf_table(b: Block, width: float) -> list[Any]:
    cols = b["columns"]
    longest = [min(max([len(str(c)), *(len(str(r[i])) for r in b["rows"])]), 44) for i, c in enumerate(cols)]
    # A word that cannot wrap sets the minimum width.
    word = [max(len(w) for t in [str(cols[i]), *(str(r[i]) for r in b["rows"])] for w in t.split() or [""]) for i in range(len(cols))]
    floor = [4.5 * n + 9 for n in word]
    spare = max(width - sum(floor), 0)
    widths = [f + spare * n / sum(longest) for f, n in zip(floor, longest, strict=True)]
    widths = [w * width / sum(widths) for w in widths]
    t = Table([[Paragraph(escape(str(c)), HEAD) for c in cols], *([Paragraph(escape(plain(str("–" if c is None else c))), CELL) for c in r] for r in b["rows"])], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f8fb")]), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
    return [*([Paragraph(escape(b["title"]), H2)] if b["title"] else []), t, Spacer(1, 4)]


def to_pdf(report: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm, topMargin=14 * mm, bottomMargin=15 * mm, title=report["title"], author="Zippto Intelligence")
    story: list[Any] = [Paragraph(escape(report["title"]), H1),
                        Paragraph(f"Reporting period: {escape(report['reporting_period'])}<br/>Data refreshed: {_when(report['data_refreshed_at'])}. Generated: {_when(report['generated_at'])}.", SMALL), Spacer(1, 4)]
    pending: list[Any] = []  # a heading stays with the block after it
    for b in report["blocks"]:
        if b["type"] == "heading":
            story += pending
            pending = [Paragraph(escape(b["text"]), H2)]
            continue
        if b["type"] == "paragraph":
            flow: list[Any] = [Paragraph(b["text"], BODY), Spacer(1, 3)]
        elif b["type"] == "bullets":
            flow = [ListFlowable([ListItem(Paragraph(i, BODY), leftIndent=12, spaceAfter=1.5) for i in b["items"]], bulletType="1" if b["numbered"] else "bullet",
                                 bulletFontSize=8, leftIndent=12, start=None if b["numbered"] else "•"), Spacer(1, 3)]
        else:
            flow = _pdf_table(b, doc.width)
        if pending:
            story.append(KeepTogether([*pending, *flow]))
            pending = []
        else:
            story += flow
    story += [*pending, Spacer(1, 4), Paragraph(f"<b>Method.</b> {escape(report['methodology'])}", SMALL)]

    def footer(canvas: Any, d: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(17 * mm, 8 * mm, "Zippto Intelligence")
        canvas.drawRightString(A4[0] - 17 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _when(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d %B %Y, %H:%M IST")
