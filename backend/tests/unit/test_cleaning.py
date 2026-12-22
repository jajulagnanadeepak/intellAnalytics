"""Unit tests for the cleaning rules on small synthetic frames."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from app.pipelines import cleaning as c

LAUNCH = datetime(2026, 9, 28, tzinfo=ZoneInfo("Asia/Kolkata"))


def _raw(rows: list[dict]) -> pd.DataFrame:
    base = {
        "order_id": "O0000001", "customer_id": "C000001", "store_id": "SBEN00", "rider_id": "RBEN000", "city": "Bengaluru",
        "created_at": "2026-10-01 01:00:00", "source_system": "app", "status": "DELIVERED", "gmv": "500.0", "discount": "0.0",
        "delivery_fee": "15.0", "promo_code": "", "promised_minutes": "10", "delivered_minutes": "9.0", "is_test": "False",
    }
    df = pd.DataFrame([{**base, **r} for r in rows])
    df["_source_row_number"] = range(2, 2 + len(df))
    df["_source_file"] = "orders.csv"
    df["_run_id"] = "unit"
    df["_ingested_at"] = "2026-12-21T00:00:00+00:00"
    return df


def _through_cities(df: pd.DataFrame) -> pd.DataFrame:
    stores = pd.DataFrame({"store_id": ["SBEN00", "SMUM00"], "city": ["Bengaluru", "Mumbai"], "night_enabled": [True, True]})
    typed, _ = c.cast_order_types(df)
    typed, _, _ = c.normalise_timestamps(typed, LAUNCH, 0, 4)
    typed, _, _ = c.normalise_cities(typed, stores)
    return typed


# ----------------------------------------------------------------------------- cities
@pytest.mark.parametrize("raw,expected", [
    ("Bombay", "Mumbai"), ("mumbai", "Mumbai"), ("bengaluru ", "Bengaluru"), ("BLR", "Bengaluru"),
    ("Bangalore", "Bengaluru"), ("Gurgaon", "Gurugram"), ("gurugram", "Gurugram"), ("Hyd", "Hyderabad"), ("hyderabad ", "Hyderabad"),
])
def test_city_aliases_map_to_canonical(raw: str, expected: str) -> None:
    assert c.normalise_city(pd.Series([raw])).iloc[0] == expected


def test_unknown_city_stays_null() -> None:
    assert pd.isna(c.normalise_city(pd.Series(["Pune"])).iloc[0])


# ----------------------------------------------------------------------------- timezones
def test_timezone_classification_uses_format_and_source() -> None:
    ts = pd.Series(["2026-08-03T01:39:24Z", "2026-08-03 07:09:24", "2026-08-03 07:09:24", "garbage"])
    src = pd.Series(["legacy_pos", "app", "legacy_pos", "app"])
    assert c.classify_timezone(ts, src).tolist() == ["UTC", "IST", "UNKNOWN", "UNKNOWN"]


def test_utc_and_ist_conversion_agree_for_cross_system_pair() -> None:
    ts = pd.Series(["2026-08-03T01:39:24Z", "2026-08-03 07:09:24"])
    tz = pd.Series(["UTC", "IST"])
    utc, ist = c.to_utc_and_ist(ts, tz)
    assert utc.iloc[0] == utc.iloc[1] == pd.Timestamp("2026-08-03 01:39:24")
    assert ist.iloc[0] == pd.Timestamp("2026-08-03 07:09:24")


@pytest.mark.parametrize("ist_text,night,since", [
    ("2026-10-01 00:00:00", True, True),
    ("2026-10-01 03:59:59", True, True),
    ("2026-10-01 04:00:00", False, True),
    ("2026-09-30 23:59:59", False, True),
    ("2026-09-27 23:59:59", False, False),
    ("2026-09-28 00:00:00", True, True),
])
def test_night_and_launch_boundaries(ist_text: str, night: bool, since: bool) -> None:
    df = _through_cities(_raw([{"created_at": ist_text}]))
    assert bool(df["is_night"].iloc[0]) is night
    assert bool(df["is_since_launch"].iloc[0]) is since


def test_utc_row_just_before_launch_in_utc_is_night_after_launch_in_ist() -> None:
    # 27 Sep 18:45 UTC = 28 Sep 00:15 IST -> a since-launch night order.
    df = _through_cities(_raw([{"created_at": "2026-09-27T18:45:00Z", "source_system": "legacy_pos"}]))
    assert df["created_at_ist"].iloc[0] == pd.Timestamp("2026-09-28 00:15:00")
    assert bool(df["is_night"].iloc[0]) and bool(df["is_since_launch"].iloc[0])
    assert df["created_at_raw"].iloc[0] == "2026-09-27T18:45:00Z"
    assert df["source_timezone"].iloc[0] == "UTC"


# ----------------------------------------------------------------------------- tests, duplicates, refunds
def test_test_orders_are_quarantined() -> None:
    df = _through_cities(_raw([{}, {"order_id": "T0000002", "customer_id": "C_TEST_QA", "is_test": "True", "gmv": "1.0"}]))
    kept, test, issue, _ = c.remove_test_orders(df)
    assert kept["order_id"].tolist() == ["O0000001"]
    assert test["order_id"].tolist() == ["T0000002"]
    assert issue.records_removed == 1 and issue.validation_passed


def test_cross_system_duplicate_collapses_to_app_row() -> None:
    df = _through_cities(_raw([
        {"created_at": "2026-08-03T01:39:24Z", "source_system": "legacy_pos", "city": "Bangalore"},
        {"created_at": "2026-08-03 07:09:24", "source_system": "app"},
    ]))
    kept, removed, issue, _ = c.remove_duplicates(df)
    assert len(kept) == 1 and kept["source_system"].iloc[0] == "app"
    assert len(removed) == 1 and issue.validation_passed
    assert issue.details["pair_types"]["cross_system_and_city"] == 1


def test_repeat_purchase_with_new_order_id_is_not_a_duplicate() -> None:
    df = _through_cities(_raw([
        {"order_id": "O0000001", "created_at": "2026-10-01 10:00:00"},
        {"order_id": "O0000002", "created_at": "2026-10-01 10:30:00"},
    ]))
    kept, removed, issue, _ = c.remove_duplicates(df)
    assert len(kept) == 2 and len(removed) == 0
    assert issue.details["legit_repeat_rows_same_customer_same_day"] == 2


def test_conflicting_duplicate_fails_validation() -> None:
    df = _through_cities(_raw([{"gmv": "500.0"}, {"gmv": "650.0"}]))
    _, _, issue, _ = c.remove_duplicates(df)
    assert issue.details["conflicting_keys"] == 1
    assert issue.validation_passed is False


def test_refunds_are_split_and_linked_to_parent() -> None:
    df = _through_cities(_raw([
        {"order_id": "O0000001", "gmv": "500.0"},
        {"order_id": "O0000001-R", "status": "REFUNDED", "gmv": "-200.0", "delivered_minutes": "", "delivery_fee": "0.0",
         "created_at": "2026-10-01 07:00:00"},
    ]))
    orders, refunds, issue, _ = c.split_refunds(df)
    assert orders["order_id"].tolist() == ["O0000001"]
    assert refunds["order_id"].tolist() == ["O0000001"] and refunds["refund_id"].tolist() == ["O0000001-R"]
    assert refunds["refund_amount"].iloc[0] == 200.0
    assert refunds["refund_lag_hours"].iloc[0] == 6.0
    assert issue.validation_passed
    fact = c.enrich_orders(orders, refunds)
    assert fact["refund_amount"].iloc[0] == 200.0 and bool(fact["is_refunded"].iloc[0])


def test_refund_larger_than_order_fails_validation() -> None:
    df = _through_cities(_raw([
        {"order_id": "O0000001", "gmv": "100.0"},
        {"order_id": "O0000001-R", "status": "REFUNDED", "gmv": "-300.0", "delivered_minutes": ""},
    ]))
    _, _, issue, _ = c.split_refunds(df)
    assert issue.validation_passed is False


# ----------------------------------------------------------------------------- types / durations
def test_type_casting_reports_float_coded_minutes() -> None:
    typed, issue = c.cast_order_types(_raw([{"delivered_minutes": "12.0"}, {"status": "CANCELLED", "delivered_minutes": ""}]))
    assert str(typed["delivered_minutes"].dtype) == "Int64"
    assert typed["delivered_minutes"].iloc[0] == 12 and pd.isna(typed["delivered_minutes"].iloc[1])
    assert issue.details["delivered_minutes_float_coded"] == 1 and issue.validation_passed


def test_duration_rules_flag_impossible_values() -> None:
    df = _through_cities(_raw([{"delivered_minutes": "-3.0"}, {"delivered_minutes": "500.0"}, {"status": "DELIVERED", "delivered_minutes": ""}]))
    issue, _ = c.audit_delivery_durations(df, df)
    v = issue.details["violations_before"]
    assert v["duration_not_positive"] == 1 and v["duration_over_120_min"] == 1 and v["delivered_without_duration"] == 1
    assert issue.validation_passed is False


def test_on_time_only_defined_for_delivered() -> None:
    df = _through_cities(_raw([{"delivered_minutes": "10.0"}, {"order_id": "O2", "delivered_minutes": "11.0"},
                               {"order_id": "O3", "status": "CANCELLED", "delivered_minutes": ""}]))
    fact = c.enrich_orders(df, pd.DataFrame(columns=["order_id", "refund_amount"]))
    by_id = fact.set_index("order_id")["on_time"]
    assert by_id["O0000001"] == True and by_id["O2"] == False and pd.isna(by_id["O3"])  # noqa: E712
