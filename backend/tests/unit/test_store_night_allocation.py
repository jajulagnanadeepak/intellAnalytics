"""Store-night cost allocation, refunds and time boundaries on a warehouse with known answers.

The real dataset has no store-night without orders, so only synthetic data can prove that case.
"""
from __future__ import annotations

import pytest

from app.analytics.warehouse import AnalyticsWarehouse
from app.services.analytics import OrderAnalyticsService, UnitEconomicsService
from tests.unit import mini_warehouse


@pytest.fixture(scope="module")
def warehouse(tmp_path_factory) -> AnalyticsWarehouse:
    return AnalyticsWarehouse(mini_warehouse.build(tmp_path_factory.mktemp("mini")))


def test_every_store_night_is_costed(warehouse) -> None:
    a = UnitEconomicsService(warehouse).store_night_allocation()
    assert (a["store_nights"], a["zero_order_store_nights"], a["delivered_night_orders"]) == (9, 5, 5)
    assert a["total_night_store_cost"] == 9 * 2300
    assert a["cost_allocated_to_orders"] == 4 * 2300
    assert a["zero_order_night_store_cost"] == 5 * 2300
    assert a["reconciliation_difference"] == pytest.approx(0)


def test_question_6_includes_empty_store_nights(warehouse) -> None:
    rows = {r["period"]: r for r in OrderAnalyticsService(warehouse).question_rows(6)}
    assert rows["night"]["contribution_margin_per_order"] == pytest.approx((5 * 70 - 9 * 2300) / 5)
    # The common mistake, dividing cost over active store-nights only, would give a much better number.
    assert rows["night"]["contribution_margin_per_order"] < (5 * 70 - 4 * 2300) / 5
    assert rows["day"]["contribution_margin_per_order"] == pytest.approx(0.22 * 500 + 15 - (42 + 34) / 2 - 7)


@pytest.mark.parametrize("dimension", ["city", "store", "week", "hour"])
def test_every_breakdown_adds_up_to_the_total(warehouse, dimension) -> None:
    rows = UnitEconomicsService(warehouse).by_dimension(dimension, "night")
    assert sum(r["night_store_cost"] for r in rows) == pytest.approx(9 * 2300)
    assert sum(r["contribution_margin"] for r in rows) == pytest.approx(5 * 70 - 9 * 2300)


def test_city_margin_carries_its_own_store_nights(warehouse) -> None:
    rows = {r["city_name"]: r for r in OrderAnalyticsService(warehouse).question_rows(7)}
    assert rows["Bengaluru"]["contribution_margin_per_night_order"] == pytest.approx((4 * 70 - 6 * 2300) / 4)
    assert rows["Mumbai"]["contribution_margin_per_night_order"] == pytest.approx((70 - 3 * 2300) / 1)
    assert rows["Mumbai"]["worst_rank"] == 1


def test_night_boundaries_and_utc_rows_reach_the_metrics(warehouse) -> None:
    r = OrderAnalyticsService(warehouse).question_rows(3)[0]
    # Night: 00:00:00, 01:00, 03:59:59, 02:00 and a UTC row that is 01:00 IST. Day: 04:00:00 and noon. Pre-launch order excluded.
    assert (r["night_orders"], r["all_orders"]) == (5, 7)
    assert OrderAnalyticsService(warehouse).question_rows(11)[0]["utc_rows"] == 1


def test_refund_follows_its_order_not_its_own_timestamp(warehouse) -> None:
    rows = {r["period"]: r for r in OrderAnalyticsService(warehouse).question_rows(9)}
    assert rows["night"]["refund_rate_pct"] == pytest.approx(100 * 200 / 2500)  # refund stamped 08:00, order placed 02:00
    assert rows["day"]["refund_rate_pct"] == 0
    mumbai = next(r for r in OrderAnalyticsService(warehouse).question_rows(2) if r["city_name"] == "Mumbai")
    assert mumbai["net_gmv"] == 300


def test_other_answers_on_known_data(warehouse) -> None:
    o = OrderAnalyticsService(warehouse)
    assert o.question_rows(1)[0]["delivered_orders"] == 8
    on_time = {r["period"]: r["on_time_pct"] for r in o.question_rows(5)}
    assert on_time == {"night": 80.0, "day": 100.0}  # exactly on the promise counts as on time
    repeat = o.question_rows(8)[0]
    assert (repeat["repeat_customers"], repeat["night_customers"]) == (1, 3)
    assert o.question_rows(10)[0]["duplicate_rows_removed"] == 1


def test_experiment_denominator_keeps_users_without_orders(warehouse) -> None:
    r = OrderAnalyticsService(warehouse).question_rows(12)[0]
    assert (r["free_delivery_users"], r["control_users"]) == (2, 2)  # customer 4 never ordered
    assert r["free_delivery_orders_per_user"] == 1.5 and r["control_orders_per_user"] == 1.0
    assert r["lift_pct"] == pytest.approx(50)


def test_waterfall_steps_add_up(warehouse) -> None:
    steps = UnitEconomicsService(warehouse).waterfall("night", "total")["steps"]
    assert sum(s["value"] for s in steps if s["kind"] == "step") + steps[0]["value"] == pytest.approx(steps[-1]["value"])
