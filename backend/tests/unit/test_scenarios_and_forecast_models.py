"""Scenario arithmetic and forecasting models on inputs with known answers."""
from __future__ import annotations

import numpy as np
import pytest
from pydantic import ValidationError

from app.schemas.analytics import ScenarioInputs
from app.services.analytics import forecasting as f
from app.services.analytics.scenarios import project

BASE = {"night_customers": 100, "orders_per_repeat_customer": 4.0, "gross_margin": 0.22, "aov": 500.0, "store_nights": 10}
LEVERS = {"repeat_rate": 0.5, "demand_change": 0.0, "fee_response_factor": 1.0, "subsidy": 0.0, "discount_rate": 0.0, "rider_cost": 58.0,
          "packaging_cost": 7.0, "store_cost": 2300.0}


def test_projection_arithmetic() -> None:
    r = project(BASE, LEVERS)
    assert r["orders"] == 100 * (0.5 + 0.5 * 4)
    assert r["variable_margin_per_order"] == pytest.approx(110 + 25 - 58 - 7)
    assert r["contribution_margin"] == pytest.approx(250 * 70 - 23_000)


@pytest.mark.parametrize("lever,value,direction", [
    ("subsidy", 25, -1), ("rider_cost", 70, -1), ("packaging_cost", 10, -1), ("store_cost", 3000, -1), ("discount_rate", 0.1, -1),
    ("demand_change", 0.2, 1), ("repeat_rate", 0.9, 1), ("rider_cost", 40, 1), ("store_cost", 1000, 1)])
def test_each_lever_moves_margin_the_right_way(lever, value, direction) -> None:
    change = project(BASE, {**LEVERS, lever: value})["contribution_margin"] - project(BASE, LEVERS)["contribution_margin"]
    assert np.sign(change) == direction


def test_break_even_values_give_zero_margin() -> None:
    be = project(BASE, LEVERS)["break_even"]
    assert project(BASE, {**LEVERS, "demand_change": be["demand_change_needed_pct"] / 100})["contribution_margin"] == pytest.approx(0, abs=1e-6)
    assert project(BASE, {**LEVERS, "store_cost": be["store_cost_per_store_night"]})["contribution_margin"] == pytest.approx(0, abs=1e-6)
    assert project(BASE, {**LEVERS, "rider_cost": be["rider_cost_per_order"]})["contribution_margin"] == pytest.approx(0, abs=1e-6)
    assert project({**BASE, "aov": be["average_order_value"]}, LEVERS)["contribution_margin"] == pytest.approx(0, abs=1e-6)
    assert project(BASE, {**LEVERS, "subsidy": f_subsidy(be)})["contribution_margin"] == pytest.approx(0, abs=1e-6)


def f_subsidy(be: dict) -> float:
    return 25.0 - be["average_delivery_fee"]


def test_no_volume_breaks_even_when_each_order_loses_money() -> None:
    be = project(BASE, {**LEVERS, "rider_cost": 200.0})["break_even"]
    assert be["orders_per_store_night"] is None and be["demand_change_needed_pct"] is None


def test_zero_demand_still_pays_for_the_stores() -> None:
    r = project(BASE, {**LEVERS, "demand_change": -1.0})
    assert r["orders"] == 0 and r["contribution_margin"] == -23_000 and r["contribution_margin_per_order"] is None


@pytest.mark.parametrize("bad", [{"delivery_fee_subsidy_inr": 26}, {"repeat_rate_pct": 101}, {"discount_rate_pct": -1}, {"unknown": 1}])
def test_invalid_inputs_are_rejected(bad) -> None:
    with pytest.raises(ValidationError):
        ScenarioInputs(**bad)


def test_baselines() -> None:
    y = np.arange(14.0)
    assert f.seasonal_naive(y, 0, 10).tolist() == [7, 8, 9, 10, 11, 12, 13, 7, 8, 9]
    assert f.moving_average(y, 0, 3).tolist() == [6.5] * 3


@pytest.mark.parametrize("model", ["seasonal_naive", "exponential_smoothing", "poisson_regression"])
def test_models_recover_a_weekly_pattern(model) -> None:
    week = np.array([80, 80, 80, 80, 120, 160, 140.0])
    y = np.tile(week, 6) + np.random.default_rng(0).normal(0, 0.5, 42)
    pred = f.MODELS[model][1](np.round(y), 0, 28)
    assert np.abs(pred - np.tile(week, 4)).max() < 4


def test_accuracy_metrics() -> None:
    r = f.accuracy(np.array([10.0, 20, 30]), np.array([12.0, 20, 27]))
    assert r["mae"] == pytest.approx(5 / 3) and r["rmse"] == pytest.approx(np.sqrt(13 / 3))
    assert r["wape_pct"] == pytest.approx(100 * 5 / 60) and r["bias_pct"] == pytest.approx(-100 / 60)
