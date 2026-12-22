"""Business analytics endpoints. Results are cached until the warehouse is rebuilt."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Path

from app.analytics.warehouse import AnalyticsWarehouse, clean_value
from app.api.deps import get_warehouse, require
from app.models import User
from app.schemas.analytics import AnalysisResponse, AnswerTable, QuestionAnswer, ScenarioInputs
from app.services import audit_service
from app.services.analytics import (
    BusinessInsightsService,
    CustomerRetentionService,
    ExperimentAnalysisService,
    ForecastingService,
    OrderAnalyticsService,
    ScenarioSimulationService,
    UnitEconomicsService,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])
Period = Literal["night", "day", "all"]


def _out(name: str, data: Any) -> dict[str, Any]:
    return {"analysis": name, "data": clean_value(data)}


# ---------------------------------------------------------------------- questions and insights
@router.get("/questions", dependencies=[Depends(require("reports", "data"))], response_model=AnswerTable, summary="Answer table: all 12 business questions with SQL and validation")
def questions(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return BusinessInsightsService(w).answer_table()


@router.get("/questions/{question_id}", dependencies=[Depends(require("reports", "data"))], response_model=QuestionAnswer, summary="One business question")
def question(question_id: int = Path(ge=1, le=12), w: AnalyticsWarehouse = Depends(get_warehouse)):
    return BusinessInsightsService(w).question(question_id)


@router.get("/insights", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Findings and recommendations")
def insights(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("insights", BusinessInsightsService(w).summary())


# ---------------------------------------------------------------------- orders
@router.get("/orders/{dimension}", dependencies=[Depends(require("overview"))], response_model=AnalysisResponse, summary="Order KPIs by period, city, week or hour")
def orders(dimension: Literal["period", "city", "week", "hour"], since_launch: bool = True, w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out(f"orders_by_{dimension}", OrderAnalyticsService(w).breakdown(dimension, since_launch))


# ---------------------------------------------------------------------- unit economics
@router.get("/unit-economics/summary", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Contribution margin night vs day, break-even and sensitivity")
def ue_summary(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("unit_economics_summary", UnitEconomicsService(w).summary())


@router.get("/unit-economics/allocation", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Night store cost allocation and cost assumptions")
def ue_allocation(w: AnalyticsWarehouse = Depends(get_warehouse)):
    s = UnitEconomicsService(w)
    return _out("night_store_cost_allocation", {"allocation": s.store_night_allocation(), "cost_assumptions": s.cost_assumptions()})


@router.get("/unit-economics/worst-city", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Worst city for night margin, with ranking uncertainty")
def ue_worst_city(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("worst_city", UnitEconomicsService(w).worst_city())


@router.get("/unit-economics/by/{dimension}", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Contribution margin by city, store, week or hour")
def ue_by(dimension: Literal["city", "store", "week", "hour"], period: Period = "night", w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out(f"margin_by_{dimension}", UnitEconomicsService(w).by_dimension(dimension, period))


@router.get("/unit-economics/waterfall", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Waterfall steps from GMV to contribution margin")
def ue_waterfall(period: Period = "night", basis: Literal["per_order", "total"] = "per_order", w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("margin_waterfall", UnitEconomicsService(w).waterfall(period, basis))


@router.get("/unit-economics/heatmap", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Night margin per order, city or store by week or hour")
def ue_heatmap(rows: Literal["city", "store"] = "city", columns: Literal["week", "hour"] = "week", w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("margin_heatmap", UnitEconomicsService(w).heatmap(rows, columns))


# ---------------------------------------------------------------------- experiment
@router.get("/experiment/validation", dependencies=[Depends(require("experiment"))], response_model=AnalysisResponse, summary="Randomisation checks")
def experiment_validation(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("experiment_validation", ExperimentAnalysisService(w).validation())


@router.get("/experiment/results", dependencies=[Depends(require("experiment"))], response_model=AnalysisResponse, summary="Treatment effects with confidence intervals and tests")
def experiment_results(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("experiment_results", ExperimentAnalysisService(w).treatment_effects())


@router.get("/experiment/novelty", dependencies=[Depends(require("experiment"))], response_model=AnalysisResponse, summary="Weekly effects and novelty trend")
def experiment_novelty(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("experiment_novelty", ExperimentAnalysisService(w).novelty())


# ---------------------------------------------------------------------- customers
@router.get("/customers/summary", dependencies=[Depends(require("customers"))], response_model=AnalysisResponse, summary="Repeat rate, segments and lifetime activity")
def customers_summary(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("customer_summary", CustomerRetentionService(w).summary())


@router.get("/customers/retention", dependencies=[Depends(require("customers"))], response_model=AnalysisResponse, summary="Weekly cohort retention")
def customers_retention(scope: Literal["night", "all"] = "night", w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("cohort_retention", CustomerRetentionService(w).retention(scope))


@router.get("/customers/frequency", dependencies=[Depends(require("customers"))], response_model=AnalysisResponse, summary="Orders per customer")
def customers_frequency(period: Period = "night", w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("order_frequency", CustomerRetentionService(w).order_frequency(period))


@router.get("/customers/new-vs-returning", dependencies=[Depends(require("customers"))], response_model=AnalysisResponse, summary="New and returning night customers per week")
def customers_new_returning(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("new_vs_returning", CustomerRetentionService(w).new_vs_returning())


@router.get("/customers/daytime-comparison", dependencies=[Depends(require("customers"))], response_model=AnalysisResponse, summary="Do night customers order more by day?")
def customers_daytime(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("daytime_comparison", CustomerRetentionService(w).daytime_comparison())


# ---------------------------------------------------------------------- forecast
@router.get("/forecast", dependencies=[Depends(require("forecast"))], response_model=AnalysisResponse, summary="Four-week night demand forecast, total and by city")
def forecast(model: Literal["seasonal_naive", "moving_average", "exponential_smoothing", "poisson_regression"] | None = None,
             w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("night_demand_forecast", ForecastingService(w).forecast(model))


@router.get("/forecast/evaluation", dependencies=[Depends(require("forecast"))], response_model=AnalysisResponse, summary="Time-based accuracy of every model against the baseline")
def forecast_evaluation(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("forecast_evaluation", ForecastingService(w).evaluation())


# ---------------------------------------------------------------------- scenarios
@router.get("/scenarios/baseline", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Observed values the simulator starts from")
def scenario_baseline(city: str | None = None, w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("scenario_baseline", ScenarioSimulationService(w).baseline(city))


@router.post("/scenarios/simulate", response_model=AnalysisResponse, summary="Project contribution margin and break-even for changed assumptions")
def scenario_simulate(inputs: ScenarioInputs, user: User = Depends(require("finance")), w: AnalyticsWarehouse = Depends(get_warehouse)):
    audit_service.record("scenario", user, detail={"inputs": inputs.model_dump(mode="json", exclude_defaults=True)})
    return _out("scenario_simulation", ScenarioSimulationService(w).simulate(inputs))


@router.get("/scenarios/fee-options", dependencies=[Depends(require("finance"))], response_model=AnalysisResponse, summary="Charge the fee or deliver free, by city")
def scenario_fee_options(w: AnalyticsWarehouse = Depends(get_warehouse)):
    return _out("fee_options", BusinessInsightsService(w).fee_scenarios())
