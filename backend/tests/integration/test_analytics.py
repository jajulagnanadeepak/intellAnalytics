"""Phase 2 on the real dataset: answers, reconciliation, experiment, forecast and every endpoint.

Expected answers were observed on Night Owl v1.1; a change in a cleaning rule, a dbt model or a query that moves them fails here.
"""
from __future__ import annotations

import json

import pytest

from app.analytics import crosscheck
from app.analytics.warehouse import AnalyticsWarehouse
from app.schemas.analytics import ScenarioInputs
from app.services.analytics import (
    BusinessInsightsService,
    CustomerRetentionService,
    ExperimentAnalysisService,
    ForecastingService,
    OrderAnalyticsService,
    ScenarioSimulationService,
    UnitEconomicsService,
)
from app.services.analytics.insights import QUESTIONS

pytestmark = pytest.mark.integration
API = "/api/v1/analytics"


@pytest.fixture(scope="module")
def wh(pipeline_env) -> AnalyticsWarehouse:
    return AnalyticsWarehouse(pipeline_env["settings"])


# ------------------------------------------------------------------ 12 questions
EXPECTED = {
    1: {"delivered_orders": 316_981},
    2: {"Bengaluru": 32_123_771.74, "Mumbai": 29_164_027.49, "Gurugram": 17_017_372.66, "Hyderabad": 16_815_852.52,
        "rank_1": "Bengaluru", "rank_2": "Mumbai", "rank_3": "Gurugram", "rank_4": "Hyderabad"},
    3: {"night_share_pct": 16.8904},
    4: {"night": 475.0760, "day": 575.3008},
    5: {"night": 80.3122, "day": 66.5840},
    6: {"night": -21.5218, "day": 97.1743},
    7: {"worst_city": "Hyderabad", "margin": -52.1431},
    8: {"repeat_rate_pct": 85.7159, "night_customers": 8_968},
    9: {"night": 2.7188, "day": 1.8104},
    10: {"duplicate_rows": 3_685},
    11: {"utc_rows": 102_224},
    12: {"free_delivery": 0.746706, "control": 0.650129, "lift_pct": 14.8550},
}


@pytest.fixture(scope="module")
def pandas_answers(pipeline_env) -> dict:
    return crosscheck.compute(pipeline_env["settings"])


@pytest.mark.parametrize("qid", sorted(EXPECTED))
def test_question_sql_matches_expected_and_pandas(wh, pandas_answers, qid) -> None:
    values = QUESTIONS[qid].checked(OrderAnalyticsService(wh).question_rows(qid))
    assert values.keys() == EXPECTED[qid].keys()
    for key, expected in EXPECTED[qid].items():
        if isinstance(expected, str):
            assert values[key] == expected == pandas_answers[qid][key]
        else:
            assert values[key] == pytest.approx(expected, abs=6e-5 if qid not in (2, 12) else 0.011)
            assert values[key] == pytest.approx(pandas_answers[qid][key], abs=0.006, rel=1e-9)


def test_answer_table_is_complete_and_validated(wh) -> None:
    t = BusinessInsightsService(wh).answer_table()
    assert [q["id"] for q in t["questions"]] == list(range(1, 13)) and t["all_validated"]
    for q in t["questions"]:
        assert all(q[k] for k in ("question", "metric_definition", "numerator", "denominator", "answer", "result", "sql", "calculation", "data_source", "validation", "interpretation"))


# ------------------------------------------------------------------ unit economics
def test_store_nights_and_reconciliation(wh) -> None:
    a = UnitEconomicsService(wh).store_night_allocation()
    assert (a["store_nights"], a["total_night_store_cost"]) == (16 * 56, 16 * 56 * 2300)
    assert abs(a["reconciliation_difference"]) < 0.01


def test_margin_identity_holds_per_period(wh) -> None:
    for p in UnitEconomicsService(wh).summary()["periods"].values():
        assert p["net_revenue"] == pytest.approx(0.22 * (p["gmv"] - p["discount"]) + p["delivery_fee"])
        assert p["contribution_margin"] == pytest.approx(p["net_revenue"] - p["rider_cost"] - p["packaging_cost"] - p["night_store_cost"])


@pytest.mark.parametrize("period", ["night", "day", "all"])
@pytest.mark.parametrize("dimension", ["city", "store", "week", "hour"])
def test_breakdowns_add_up(wh, dimension, period) -> None:
    u = UnitEconomicsService(wh)
    total = u.summary()["periods"][period]
    rows = u.by_dimension(dimension, period)
    assert sum(r["orders"] for r in rows) == total["orders"]
    assert sum(r["contribution_margin"] for r in rows) == pytest.approx(total["contribution_margin"], abs=0.01)


# ------------------------------------------------------------------ experiment
def test_experiment_is_valid_and_uses_all_assigned_users(wh) -> None:
    e = ExperimentAnalysisService(wh)
    assert e.validation()["valid"]
    r = e.treatment_effects()
    assert r["assigned_users"] == {"treatment": 21_098, "control": 20_902}
    by = {x["key"]: x for x in r["results"]}
    sql = OrderAnalyticsService(wh).question_rows(12)[0]
    assert by["orders_per_user"]["treatment"] == pytest.approx(sql["free_delivery_orders_per_user"])
    assert by["orders_per_user"]["lift_pct"] == pytest.approx(sql["lift_pct"])


def test_significance_claims_follow_the_evidence(wh) -> None:
    r = ExperimentAnalysisService(wh).treatment_effects()
    for x in r["results"]:
        low, high = x["difference_ci"]
        assert low < x["difference"] < high
        assert x["significant"] == (x["p_value_holm"] < 0.05)
        assert x["significant"] == (low > 0 or high < 0)
        assert x["p_value_holm"] >= x["p_value"]
        if x["p_value_permutation"] is not None:
            assert (x["p_value_permutation"] < 0.05) == (x["p_value"] < 0.05)
    significant = {x["key"] for x in r["results"] if x["significant"]}
    assert "conversion" not in significant and {"orders_per_user", "margin_per_user"} <= significant


def test_weekly_effects_add_up_and_decline(wh) -> None:
    e = ExperimentAnalysisService(wh)
    n = e.novelty()
    total = next(x for x in e.treatment_effects()["results"] if x["key"] == "orders_per_user")
    assert len(n["weeks"]) == 8
    assert sum(w["treatment_orders_per_user"] for w in n["weeks"]) == pytest.approx(total["treatment"])
    assert sum(w["control_orders_per_user"] for w in n["weeks"]) == pytest.approx(total["control"])
    assert n["trend"]["verdict"] == "declining" and n["trend"]["change_in_lift_ci"][1] < 0


# ------------------------------------------------------------------ customers
def test_customer_segments_and_repeat_rate(wh) -> None:
    s = CustomerRetentionService(wh).summary()
    seg = {x["segment"]: x["customers"] for x in s["segments"]}
    assert sum(seg.values()) == 42_000
    assert seg["night_only"] + seg["day_and_night"] == s["night_repeat"]["night_customers"] == 8_968
    assert sum(x["customers"] for x in CustomerRetentionService(wh).order_frequency()["distribution"]) == 8_968


def test_retention_does_not_report_unobserved_weeks(wh) -> None:
    r = CustomerRetentionService(wh).retention("night")
    assert [len(c["retained_pct"]) for c in r["cohorts"]] == list(range(8, 0, -1))
    assert sum(c["customers"] for c in r["cohorts"]) == 8_968


def test_daytime_answer_matches_its_interval(wh) -> None:
    d = CustomerRetentionService(wh).daytime_comparison()
    low, high = d["matched"]["difference_ci"]
    assert low < 0 < high and d["answer"].startswith("No measurable difference")


# ------------------------------------------------------------------ forecast
def test_forecast_evaluation_is_time_based_with_a_baseline(wh) -> None:
    f = ForecastingService(wh)
    e = f.evaluation()
    hold = e["validation"]["holdout"]
    assert hold["train"][1] < hold["test"][0]
    assert sum(m["is_baseline"] for m in e["models"]) == 1
    best = min(e["models"], key=lambda m: m["rolling_origin"]["wape_pct"])
    assert best["model"] == e["selected_model"] and best["wape_improvement_vs_baseline_pct"] >= 0


def test_backtest_never_sees_the_future(wh) -> None:
    f = ForecastingService(wh)
    y = f.daily()
    changed = y.copy()
    changed.iloc[28:] = 0
    for model in ("seasonal_naive", "moving_average", "exponential_smoothing", "poisson_regression"):
        assert f._predict(changed.iloc[:28], model, 28).equals(f._backtest()[model][28])


def test_forecast_shape_and_coherence(wh) -> None:
    fc = ForecastingService(wh).forecast()
    total, cities = fc["series"][0], fc["series"][1:]
    assert len(cities) == 4 and all(len(s["points"]) == 28 for s in fc["series"])
    assert total["forecast_28_days"] == pytest.approx(sum(c["forecast_28_days"] for c in cities))
    for p in total["points"]:
        assert 0 <= p["low_95"] <= p["low_80"] <= p["forecast"] <= p["high_80"] <= p["high_95"]


# ------------------------------------------------------------------ scenarios
def test_no_change_scenario_reproduces_observed_margin(wh) -> None:
    s = ScenarioSimulationService(wh)
    for city in (None, "Mumbai"):
        r = s.simulate(ScenarioInputs(city=city))
        assert r["change_in_contribution_margin"] == pytest.approx(0, abs=0.01)
    assert s.baseline()["contribution_margin"] == pytest.approx(UnitEconomicsService(wh).summary()["periods"]["night"]["contribution_margin"])


def test_fee_for_everyone_matches_the_control_group(wh) -> None:
    """With the measured lift, 'everyone pays' must equal control behaviour scaled to all users."""
    r = ScenarioSimulationService(wh).simulate(ScenarioInputs(delivery_fee_subsidy_inr=0, fee_response="full_period"))
    q = OrderAnalyticsService(wh).question_rows(12)[0]
    assert r["projected"]["orders"] == pytest.approx(q["control_orders_per_user"] * 42_000, rel=1e-6)


# ------------------------------------------------------------------ API
GET_PATHS = [
    "questions", "insights", "orders/period", "orders/city", "orders/week?since_launch=false", "orders/hour",
    "unit-economics/summary", "unit-economics/allocation", "unit-economics/worst-city", "unit-economics/by/city", "unit-economics/by/store?period=all",
    "unit-economics/by/week", "unit-economics/by/hour?period=all", "unit-economics/waterfall?basis=total", "unit-economics/heatmap",
    "unit-economics/heatmap?rows=store&columns=hour", "experiment/validation", "experiment/results", "experiment/novelty", "customers/summary",
    "customers/retention", "customers/retention?scope=all", "customers/frequency?period=day", "customers/new-vs-returning",
    "customers/daytime-comparison", "forecast", "forecast?model=poisson_regression", "forecast/evaluation", "scenarios/baseline",
    "scenarios/baseline?city=Mumbai", "scenarios/fee-options", *(f"questions/{i}" for i in range(1, 13)),
]


@pytest.mark.parametrize("path", GET_PATHS)
def test_get_endpoints_return_valid_data(client, path) -> None:
    r = client.get(f"{API}/{path}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("data") or body.get("questions") or body.get("result")
    json.dumps(body, allow_nan=False)


def test_dashboard_agrees_with_the_published_answers(client) -> None:
    """The filterable dashboard and the 12 SQL answers are separate code paths over the same data."""
    def kpi(**params) -> dict:
        r = client.get("/api/v1/dashboard/kpis", params=params)
        return {k["key"]: k["value"] for k in r.json()["data"]["kpis"]}

    launch = "2026-09-28"
    assert kpi()["orders"] == EXPECTED[1]["delivered_orders"]
    since, night, day = kpi(date_from=launch), kpi(date_from=launch, period="night"), kpi(date_from=launch, period="day")
    assert since["night_share"] == pytest.approx(EXPECTED[3]["night_share_pct"], abs=1e-4)
    for name, k in (("night", night), ("day", day)):
        assert k["aov"] == pytest.approx(EXPECTED[4][name], abs=1e-4)
        assert k["on_time_pct"] == pytest.approx(EXPECTED[5][name], abs=1e-4)
        assert k["margin_per_order"] == pytest.approx(EXPECTED[6][name], abs=1e-4)
        assert k["refund_rate"] == pytest.approx(EXPECTED[9][name], abs=1e-4)
    assert night["repeat_rate"] == pytest.approx(EXPECTED[8]["repeat_rate_pct"], abs=1e-4)
    assert kpi(date_from=launch, period="night", city="Hyderabad")["margin_per_order"] == pytest.approx(EXPECTED[7]["margin"], abs=1e-4)
    for city in ("Bengaluru", "Mumbai", "Gurugram", "Hyderabad"):
        assert kpi(date_from=launch, city=city)["net_gmv"] == pytest.approx(EXPECTED[2][city], abs=0.01)


@pytest.mark.parametrize("report", ["cfo-memo", "answers", "unit-economics", "experiment", "forecast", "data-quality"])
def test_reports_download(client, report) -> None:
    import io

    from pypdf import PdfReader
    pdf = PdfReader(io.BytesIO(client.get(f"/api/v1/reports/{report}/download").content))
    text = "".join(p.extract_text() for p in pdf.pages)
    assert "Reporting period" in text and "Data refreshed" in text and "Method." in text
    if report == "cfo-memo":
        assert len(pdf.pages) == 1 and "-INR 21.52" in text and "Risks and uncertainty" in text
    if report == "answers":
        assert "316,981" in text and "+14.85%" in text
    csv = client.get(f"/api/v1/reports/{report}/download?format=csv")
    assert csv.status_code == 200 and len(csv.content) > 500


@pytest.mark.parametrize("question", ["Why are night orders losing money?", "Which city has the worst night profitability?", "What happens if rider costs increase by 10%?", "Are night customers also ordering during daytime?",
                                      "Did free delivery increase order frequency?", "Which weeks experienced a demand decline?", "What should the CFO decide?"])
def test_assistant_answers_the_sample_questions(client, question) -> None:
    a = client.post("/api/v1/assistant/ask", json={"question": question}).json()
    assert a["status"] == "answered" and a["engine"] == "verified" and a["evidence"] and a["citations"] and a["calculation"]


def test_detected_insights(client) -> None:
    found = {i["key"]: i for i in client.get("/api/v1/insights/detected").json()["data"]}
    assert len(found) == 7 and found["negative_margin"]["severity"] == "critical" and found["experiment"]["evidence"] == "causal"
    assert found["refunds"]["severity"] == "clear" and found["night_demand"]["evidence"] == "correlation"


def test_large_responses(client) -> None:
    r = client.get("/api/v1/dashboard/breakdown?by=day&by=period")
    assert r.status_code == 200 and len(r.json()["data"]["rows"]) == 112 + 56
    e = client.get("/api/v1/dashboard/export?dataset=orders")
    assert e.headers["x-truncated-to"] == "50000" and e.content.count(b"\n") == 50_001


def test_every_analytics_route_is_covered(client) -> None:
    # Read the schema where the application publishes it (under /api, so it also works through the web proxy).
    schema = client.get(client.app.openapi_url)
    assert schema.status_code == 200, f"{client.app.openapi_url} answered {schema.status_code}"
    spec = schema.json()["paths"]
    routes = {p.removeprefix(f"{API}/").split("/{")[0] for p, ops in spec.items() if p.startswith(API) and "get" in ops}
    called = [p.split("?")[0] for p in GET_PATHS]
    assert all(any(c == r or c.startswith(r + "/") for c in called) for r in routes)


def test_simulate_endpoint(client) -> None:
    ok = client.post(f"{API}/scenarios/simulate", json={"delivery_fee_subsidy_inr": 0, "fee_response": "late_period", "store_cost_change_pct": -20})
    assert ok.status_code == 200 and ok.json()["data"]["assumptions"] and ok.json()["data"]["projected"]["break_even"]
    assert client.post(f"{API}/scenarios/simulate", json={"delivery_fee_subsidy_inr": 99}).status_code == 422
    assert client.post(f"{API}/scenarios/simulate", json={"city": "Pune"}).status_code == 404


@pytest.mark.parametrize("path,status", [("questions/13", 422), ("orders/rider", 422), ("unit-economics/by/rider", 422), ("forecast?model=prophet", 422),
                                         ("scenarios/baseline?city=Pune", 404)])
def test_invalid_requests(client, path, status) -> None:
    assert client.get(f"{API}/{path}").status_code == status


def test_results_are_cached_and_safe_to_modify(wh) -> None:
    u = UnitEconomicsService(wh)
    first = u.summary()
    first["periods"]["night"]["orders"] = -1
    assert UnitEconomicsService(wh).summary()["periods"]["night"]["orders"] == 29_343


def test_repeated_analysis_gives_identical_intervals(wh) -> None:
    from app.core.cache import clear_cache
    before = ExperimentAnalysisService(wh).novelty()
    clear_cache()
    assert ExperimentAnalysisService(wh).novelty() == before
