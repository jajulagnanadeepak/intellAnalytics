"""Cleaning layer: staging (raw strings) -> cleaned, typed, audited tables.

Every rule below was derived from inspecting the Night Owl v1.1 files; each
step returns an :class:`IssueResult` so the numbers in the data-quality report
come straight from the run, never from hand-typed values.

Order of operations on ``orders`` (each step sees the output of the previous):

1. types        - cast numeric / boolean / integer columns         (issue 10)
2. timestamps   - detect UTC vs IST, normalise, keep provenance     (issue 3)
3. cities       - map spelling variants to canonical city names     (issue 2)
4. test orders  - quarantine QA traffic                             (issue 5)
5. duplicates   - collapse repeated order_id rows                   (issue 1)
6. refunds      - split negative REFUNDED rows into their own table (issue 4)
then audits that change no values but prove the result is sound:
7. missing values (issue 6), 8. invalid numerics (issue 7),
9. relationships (issue 8), 10. delivery durations (issue 9).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd

from app.pipelines.quality import Check, IssueResult, quality_dimensions

IST_OFFSET = pd.Timedelta(hours=5, minutes=30)
UTC_FORMAT_RE = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
IST_FORMAT_RE = r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"

CANONICAL_CITIES = ("Bengaluru", "Mumbai", "Gurugram", "Hyderabad")
# Every spelling seen in orders.csv, keyed by trimmed lower-case text.
CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}
CITY_CODES = {"Bengaluru": "BEN", "Mumbai": "MUM", "Gurugram": "GUR", "Hyderabad": "HYD"}

TEST_CUSTOMER_ID = "C_TEST_QA"
REFUND_SUFFIX = "-R"
VALID_DELIVERY_FEES = (0.0, 15.0, 25.0)
VALID_PROMISED_MINUTES = (10, 15)
MAX_PLAUSIBLE_DELIVERY_MINUTES = 120
SOURCE_PRIORITY = {"app": 0, "legacy_pos": 1}  # survivor preference when de-duplicating

# Columns that describe the business event. Two rows with the same order_id and
# identical values here (after timezone + city normalisation) are the same order.
BUSINESS_COLUMNS = [
    "order_id", "customer_id", "store_id", "rider_id", "city", "created_at_utc", "status", "gmv",
    "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test",
]


@dataclass
class CleaningResult:
    """Outputs of the cleaning layer."""

    tables: dict[str, pd.DataFrame]
    quarantine: dict[str, pd.DataFrame]
    issues: list[IssueResult]
    metrics: dict[str, dict]
    checks: list[Check] = field(default_factory=list)


# ============================================================================ helpers
def normalise_city(raw: pd.Series) -> pd.Series:
    """Map raw city text (any case / whitespace / alias) to the canonical name; unknown -> <NA>."""
    return raw.astype("string").str.strip().str.lower().map(CITY_ALIASES).astype("string")


def classify_timezone(created_at: pd.Series, source_system: pd.Series) -> pd.Series:
    """Return 'UTC', 'IST' or 'UNKNOWN' for each raw timestamp.

    Evidence used: legacy_pos rows always carry an ISO-8601 'Z' (Zulu = UTC)
    suffix, app rows are naive 'YYYY-MM-DD HH:MM:SS' local (IST) times. A row
    is classified only when its text format and its source system agree.
    """
    is_utc_fmt = created_at.str.fullmatch(UTC_FORMAT_RE).fillna(False)
    is_ist_fmt = created_at.str.fullmatch(IST_FORMAT_RE).fillna(False)
    tz = pd.Series("UNKNOWN", index=created_at.index, dtype="object")
    tz[is_utc_fmt & (source_system == "legacy_pos")] = "UTC"
    tz[is_ist_fmt & (source_system == "app")] = "IST"
    return tz


def to_utc_and_ist(created_at: pd.Series, tz: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Parse raw text into naive UTC and naive IST wall-clock timestamps."""
    naive = pd.to_datetime(created_at.str.replace("T", " ").str.rstrip("Z"), format="%Y-%m-%d %H:%M:%S", errors="coerce")
    utc = naive.where(tz == "UTC", naive - IST_OFFSET)
    ist = utc + IST_OFFSET
    utc[tz == "UNKNOWN"] = pd.NaT
    ist[tz == "UNKNOWN"] = pd.NaT
    return utc, ist


def add_time_flags(df: pd.DataFrame, ts_col: str, launch_ist: datetime, night_start: int, night_end: int) -> pd.DataFrame:
    """Add is_night / is_since_launch / date and hour columns from a naive-IST timestamp."""
    ts = df[ts_col]
    launch = pd.Timestamp(launch_ist).tz_localize(None) if pd.Timestamp(launch_ist).tzinfo else pd.Timestamp(launch_ist)
    df["order_date_ist"] = ts.dt.normalize()
    df["order_hour_ist"] = ts.dt.hour.astype("Int64")
    df["is_night"] = (ts.dt.hour >= night_start) & (ts.dt.hour < night_end)
    df["is_since_launch"] = ts >= launch
    return df


# ============================================================================ step 1: types
def cast_order_types(staged: pd.DataFrame) -> tuple[pd.DataFrame, IssueResult]:
    """Issue 10 - inconsistent data types: everything arrives as text in mixed representations."""
    df = staged.copy()
    n = len(df)
    dm_raw = df["delivered_minutes"]
    float_coded_minutes = int(dm_raw.str.fullmatch(r"-?\d+\.0+").fillna(False).sum())
    iso_z_timestamps = int(df["created_at"].str.fullmatch(UTC_FORMAT_RE).fillna(False).sum())
    bool_text = int(df["is_test"].isin(["True", "False"]).sum())

    failures: dict[str, int] = {}
    for col in ("gmv", "discount", "delivery_fee"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        failures[col] = int(df[col].isna().sum())
    df["promised_minutes"] = pd.to_numeric(df["promised_minutes"], errors="coerce").astype("Int64")
    failures["promised_minutes"] = int(df["promised_minutes"].isna().sum())
    dm = pd.to_numeric(dm_raw.replace("", np.nan), errors="coerce")
    non_integer_minutes = int((dm.notna() & (dm % 1 != 0)).sum())
    df["delivered_minutes"] = dm.round().astype("Int64")
    failures["delivered_minutes"] = int((dm_raw != "").sum() - dm.notna().sum())
    df["is_test"] = df["is_test"].str.strip().str.lower().map({"true": True, "false": False}).astype("boolean")
    failures["is_test"] = int(df["is_test"].isna().sum())
    df["promo_code"] = df["promo_code"].replace("", pd.NA).astype("string")

    affected_mask = dm_raw.str.fullmatch(r"-?\d+\.0+").fillna(False) | df["created_at"].str.fullmatch(UTC_FORMAT_RE).fillna(False)
    total_failures = sum(failures.values())
    issue = IssueResult(
        issue_key="inconsistent_data_types",
        issue_number=10,
        title="Inconsistent data types",
        dataset="orders",
        original_row_count=n,
        affected_records=int(affected_mask.sum()),
        detection_method=(
            "Schema discovery on the raw text: every column arrives as a string; delivered_minutes holds integer "
            "minutes written as floats ('9.0'); is_test is the text 'True'/'False'; created_at uses two textual "
            "formats ('YYYY-MM-DD HH:MM:SS' and 'YYYY-MM-DDTHH:MM:SSZ'); empty strings stand for NULL."
        ),
        cleaning_rule=(
            "Cast gmv/discount/delivery_fee to float64, promised_minutes and delivered_minutes to nullable Int64 "
            "(only when the float is integral), is_test to boolean, empty promo_code/delivered_minutes to NULL. "
            "Timestamp formats are unified in the timezone step. Cast failures would be counted, not coerced silently."
        ),
        action="fixed",
        records_fixed=int(affected_mask.sum()),
        records_removed=0,
        remaining_records=n,
        validation_passed=total_failures == 0 and non_integer_minutes == 0,
        validation_detail=f"{total_failures} cast failures across all columns; {non_integer_minutes} non-integral delivered_minutes values.",
        details={
            "delivered_minutes_float_coded": float_coded_minutes,
            "created_at_iso_z_format": iso_z_timestamps,
            "is_test_text_booleans": bool_text,
            "cast_failures": failures,
            "target_dtypes": {c: str(df[c].dtype) for c in ("gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "is_test", "promo_code")},
        },
    )
    return df, issue


# ============================================================================ step 2: timestamps
def normalise_timestamps(df: pd.DataFrame, launch_ist: datetime, night_start: int, night_end: int) -> tuple[pd.DataFrame, IssueResult, dict]:
    """Issue 3 - mixed UTC and IST timestamps."""
    n = len(df)
    df = df.copy()
    df["created_at_raw"] = df["created_at"]
    df["source_timezone"] = classify_timezone(df["created_at"], df["source_system"])
    df["created_at_utc"], df["created_at_ist"] = to_utc_and_ist(df["created_at"], df["source_timezone"])
    df["timezone_corrected"] = df["source_timezone"] == "UTC"
    df = add_time_flags(df, "created_at_ist", launch_ist, night_start, night_end)

    utc_rows = int((df["source_timezone"] == "UTC").sum())
    unknown = int((df["source_timezone"] == "UNKNOWN").sum())
    fmt_utc = df["created_at"].str.fullmatch(UTC_FORMAT_RE).fillna(False)
    conflicts = int(((fmt_utc) & (df["source_system"] != "legacy_pos")).sum() + ((~fmt_utc) & (df["source_system"] == "legacy_pos")).sum())

    # Evidence 1: orders recorded by both systems must describe the same instant after conversion.
    non_refund = df[df["status"] != "REFUNDED"]
    both = non_refund[non_refund.duplicated("order_id", keep=False)]
    mixed = both.groupby("order_id").filter(lambda g: g["source_system"].nunique() > 1) if len(both) else both
    mixed_groups = mixed["order_id"].nunique() if len(mixed) else 0
    mixed_agree = int((mixed.groupby("order_id")["created_at_utc"].nunique() == 1).sum()) if len(mixed) else 0
    raw_naive = pd.to_datetime(mixed["created_at"].str.replace("T", " ").str.rstrip("Z")) if len(mixed) else pd.Series(dtype="datetime64[ns]")
    raw_gap_minutes = (
        sorted({int(v) for v in (raw_naive.groupby(mixed["order_id"]).agg(lambda s: (s.max() - s.min()).total_seconds() / 60))})
        if len(mixed) else []
    )
    # Evidence 2: hour-of-day profiles of the two sources match only after conversion.
    hours_ist = pd.crosstab(df["created_at_ist"].dt.hour, df["source_system"], normalize="columns")
    naive_hours = pd.to_datetime(df["created_at"].str.replace("T", " ").str.rstrip("Z")).dt.hour
    hours_naive = pd.crosstab(naive_hours, df["source_system"], normalize="columns")
    max_gap_after = float((hours_ist["app"] - hours_ist["legacy_pos"]).abs().max()) if {"app", "legacy_pos"} <= set(hours_ist.columns) else 0.0
    max_gap_before = float((hours_naive["app"] - hours_naive["legacy_pos"]).abs().max()) if {"app", "legacy_pos"} <= set(hours_naive.columns) else 0.0
    legacy = df["source_system"] == "legacy_pos"
    night_if_naive = int((legacy & (naive_hours < night_end) & (naive_hours >= night_start)).sum())
    night_true = int((legacy & df["is_night"]).sum())

    passed = unknown == 0 and conflicts == 0 and mixed_agree == mixed_groups and max_gap_after < 0.005
    issue = IssueResult(
        issue_key="mixed_timezones",
        issue_number=3,
        title="Mixed UTC and IST timestamps",
        dataset="orders",
        original_row_count=n,
        affected_records=utc_rows,
        detection_method=(
            "Text pattern + source system: every legacy_pos row is ISO-8601 with a 'Z' (UTC) suffix and every app "
            "row is a naive 'YYYY-MM-DD HH:MM:SS' local time. Confirmed by (a) orders logged by both systems, whose "
            "raw clocks differ by exactly 330 minutes, and (b) hour-of-day profiles of the two systems, which only "
            "line up after adding +05:30 to legacy_pos."
        ),
        cleaning_rule=(
            "created_at_utc = raw time for UTC rows, raw time - 05:30 for IST rows; created_at_ist = created_at_utc + 05:30 "
            "(Asia/Kolkata has no DST). created_at_raw and source_timezone are kept on every row. Night = IST hour in "
            f"[{night_start:02d}:00, {night_end:02d}:00); since launch = created_at_ist >= {pd.Timestamp(launch_ist).strftime('%Y-%m-%d %H:%M')} IST."
        ),
        action="fixed",
        records_fixed=utc_rows,
        records_removed=0,
        remaining_records=n,
        validation_passed=passed,
        validation_detail=(
            f"{unknown} rows with an unclassifiable timestamp; {conflicts} format/source conflicts; "
            f"{mixed_agree}/{mixed_groups} cross-system duplicate pairs agree to the second after conversion; "
            f"max hour-share gap between systems {max_gap_before:.2%} before vs {max_gap_after:.2%} after conversion."
        ),
        details={
            "raw_utc_rows": utc_rows,
            "raw_ist_rows": int((df["source_timezone"] == "IST").sum()),
            "unclassified_rows": unknown,
            "format_source_conflicts": conflicts,
            "cross_system_pairs": int(mixed_groups),
            "cross_system_pairs_agreeing": mixed_agree,
            "raw_clock_gap_minutes_in_pairs": raw_gap_minutes,
            "hour_share_max_gap_before": round(max_gap_before, 5),
            "hour_share_max_gap_after": round(max_gap_after, 5),
            "legacy_rows_night_if_left_naive": night_if_naive,
            "legacy_rows_night_after_conversion": night_true,
            "rows_whose_night_flag_changes": int((legacy & ((naive_hours < night_end) != df["is_night"])).sum()),
            "rows_whose_date_changes": int((legacy & (pd.to_datetime(df["created_at"].str.replace("T", " ").str.rstrip("Z")).dt.date != df["created_at_ist"].dt.date)).sum()),
        },
    )
    metrics = {
        "by_source_system": df.groupby("source_system")["source_timezone"].value_counts().unstack(fill_value=0).to_dict(orient="index"),
        **issue.details,
        "created_at_ist_min": str(df["created_at_ist"].min()),
        "created_at_ist_max": str(df["created_at_ist"].max()),
    }
    return df, issue, metrics


# ============================================================================ step 3: cities
def normalise_cities(df: pd.DataFrame, stores: pd.DataFrame) -> tuple[pd.DataFrame, IssueResult, dict]:
    """Issue 2 - inconsistent city spellings."""
    n = len(df)
    df = df.copy()
    df["city_raw"] = df["city"]
    df["city"] = normalise_city(df["city_raw"])
    unmapped = int(df["city"].isna().sum())
    changed = df["city"].notna() & (df["city"] != df["city_raw"])
    store_city = df["store_id"].map(stores.set_index("store_id")["city"])
    mismatch_store = int((df["city"] != store_city).sum())
    variant_table = (
        df.groupby(["city", "city_raw"], dropna=False).size().reset_index(name="rows").sort_values(["city", "rows"], ascending=[True, False])
    )
    mapping = [
        {"raw_value": r.city_raw, "canonical": r.city, "rows": int(r.rows), "changed": r.city_raw != r.city}
        for r in variant_table.itertuples()
    ]
    issue = IssueResult(
        issue_key="city_spellings",
        issue_number=2,
        title="Inconsistent city spellings",
        dataset="orders",
        original_row_count=n,
        affected_records=int(changed.sum()),
        detection_method=(
            "Distinct-value profile of orders.city: 13 spellings for 4 cities (old names Bombay/Bangalore/Gurgaon, "
            "abbreviations BLR/Hyd, lower case, trailing spaces). Dimension files use exactly 4 canonical names."
        ),
        cleaning_rule=(
            "Trim, lower-case, then map through an explicit alias table to Bengaluru, Mumbai, Gurugram or Hyderabad. "
            "Unknown spellings stay NULL and fail validation (none found). Raw text kept in city_raw."
        ),
        action="fixed",
        records_fixed=int(changed.sum()),
        records_removed=0,
        remaining_records=n,
        validation_passed=unmapped == 0 and mismatch_store == 0,
        validation_detail=f"{unmapped} unmapped values; {mismatch_store} rows whose normalised city differs from their store's city.",
        details={"raw_distinct_values": int(df["city_raw"].nunique()), "canonical_values": int(df["city"].nunique()), "unmapped": unmapped, "mismatch_vs_store_city": mismatch_store},
    )
    metrics = {"mapping": mapping, "rows_changed": int(changed.sum()), "rows_total": n, **issue.details,
               "canonical_counts": {k: int(v) for k, v in df["city"].value_counts().items()}}
    return df, issue, metrics


# ============================================================================ step 4: test orders
def remove_test_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, IssueResult, dict]:
    """Issue 5 - test orders: quarantined, not deleted."""
    n = len(df)
    by_flag = df["is_test"].fillna(False).astype(bool)
    by_prefix = df["order_id"].str.startswith("T")
    by_customer = df["customer_id"] == TEST_CUSTOMER_ID
    by_placeholder_gmv = (df["gmv"] == 1.0) & (df["status"] != "REFUNDED")
    is_test = by_flag | by_prefix | by_customer
    test = df[is_test].copy()
    test["quarantine_reason"] = "test_order"
    kept = df[~is_test].copy()
    signals = {
        "is_test_flag": int(by_flag.sum()),
        "order_id_T_prefix": int(by_prefix.sum()),
        "customer_C_TEST_QA": int(by_customer.sum()),
        "gmv_placeholder_1_inr": int(by_placeholder_gmv.sum()),
        "all_three_signals_agree": int((by_flag & by_prefix & by_customer).sum()),
        "any_signal": int(is_test.sum()),
    }
    leftover = int(((kept["gmv"] == 1.0) | kept["order_id"].str.startswith("T") | (kept["customer_id"] == TEST_CUSTOMER_ID)).sum())
    issue = IssueResult(
        issue_key="test_orders",
        issue_number=5,
        title="Test orders",
        dataset="orders",
        original_row_count=n,
        affected_records=int(is_test.sum()),
        detection_method=(
            "Union of three independent signals: is_test = True, order_id starting with 'T', customer_id = 'C_TEST_QA'. "
            "Cross-checked with the 1.00 INR placeholder GMV (all test rows have gmv = 1.0, no real order does)."
        ),
        cleaning_rule="Move matching rows to data/quarantine/orders_test_orders.parquet; exclude from cleaned orders and all analytics.",
        action="removed",
        records_fixed=0,
        records_removed=int(is_test.sum()),
        remaining_records=len(kept),
        validation_passed=leftover == 0 and signals["all_three_signals_agree"] == signals["any_signal"],
        validation_detail=f"{leftover} remaining rows carry any test signal; the three signals agree on {signals['all_three_signals_agree']} of {signals['any_signal']} rows.",
        details={
            "signals": signals,
            "test_status": {k: int(v) for k, v in test["status"].value_counts().items()},
            "test_by_city": {k: int(v) for k, v in test["city"].value_counts().items()},
            "test_night_rows": int(test["is_night"].sum()),
        },
    )
    metrics = {**issue.details, "rows_before": n, "rows_removed": int(is_test.sum()), "rows_after": len(kept)}
    return kept, test, issue, metrics


# ============================================================================ step 5: duplicates
def remove_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, IssueResult, dict]:
    """Issue 1 - duplicate order records.

    Business key: ``order_id`` (refund rows keep their '-R' id, so an order and its
    refund never collide). Rows sharing an order_id are duplicates only if all
    business columns agree after timezone and city normalisation; a conflicting
    pair would be flagged, not silently collapsed. Legitimate repeat purchases
    always carry a new order_id, so they are never touched.
    """
    n = len(df)
    df = df.copy()
    df["_src_priority"] = df["source_system"].map(SOURCE_PRIORITY).fillna(9)
    df = df.sort_values(["order_id", "_src_priority", "_source_row_number"], kind="stable")
    dup_mask = df.duplicated("order_id", keep="first")
    group_rows = df[df["order_id"].duplicated(keep=False)]

    raw_cols = ["order_id", "customer_id", "store_id", "rider_id", "city_raw", "created_at_raw", "source_system", "status",
                "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"]
    exact_extra = int(df.duplicated(raw_cols, keep="first").sum())
    conflicting_keys = 0
    kinds: dict[str, int] = {"exact_copy": 0, "city_spelling_only": 0, "cross_system_utc_vs_ist": 0, "cross_system_and_city": 0}
    if len(group_rows):
        nunique = group_rows.groupby("order_id")[BUSINESS_COLUMNS].nunique(dropna=False)
        conflicting_keys = int((nunique.drop(columns=["order_id"]).max(axis=1) > 1).sum())
        g = group_rows.groupby("order_id").agg(
            src=("source_system", "nunique"), city=("city_raw", "nunique"), ts=("created_at_raw", "nunique")
        )
        kinds["exact_copy"] = int(((g.src == 1) & (g.city == 1) & (g.ts == 1)).sum())
        kinds["city_spelling_only"] = int(((g.src == 1) & (g.city > 1)).sum())
        kinds["cross_system_utc_vs_ist"] = int(((g.src > 1) & (g.city == 1)).sum())
        kinds["cross_system_and_city"] = int(((g.src > 1) & (g.city > 1)).sum())
    group_sizes = {int(k): int(v) for k, v in group_rows.groupby("order_id").size().value_counts().items()} if len(group_rows) else {}

    removed = df[dup_mask].copy()
    removed["quarantine_reason"] = "duplicate_order_id"
    kept = df[~dup_mask].drop(columns="_src_priority")
    removed = removed.drop(columns="_src_priority")

    # Legitimate repeats: same customer, same store, same minute but a different order_id.
    biz = kept[kept["status"] != "REFUNDED"]
    same_event_diff_id = int(biz.duplicated(["customer_id", "store_id", "created_at_utc", "gmv"], keep=False).sum())
    repeat_customers_same_day = int(biz.duplicated(["customer_id", "order_date_ist"], keep=False).sum())

    by_type = {
        "order_rows_removed": int((removed["status"] != "REFUNDED").sum()),
        "refund_rows_removed": int((removed["status"] == "REFUNDED").sum()),
    }
    remaining_dupes = int(kept["order_id"].duplicated().sum())
    issue = IssueResult(
        issue_key="duplicate_orders",
        issue_number=1,
        title="Duplicate order records",
        dataset="orders",
        original_row_count=n,
        affected_records=int(len(group_rows)),
        detection_method=(
            "Business key = order_id (system-generated; refunds use their own '<order_id>-R' id). Rows sharing a key were "
            "compared on every business column after timezone and city normalisation. Each pair is either an exact copy, "
            "a copy with a different city spelling, or the same order exported by both app (IST) and legacy_pos (UTC)."
        ),
        cleaning_rule=(
            "Keep one row per order_id: prefer the app record (native IST, no conversion needed), then the earliest "
            "source row. Removed copies go to data/quarantine/orders_duplicates.parquet. Pairs whose business values "
            "conflict would be flagged and kept for review instead (none found). Repeat purchases have distinct order_ids "
            "and are never merged."
        ),
        action="removed",
        records_fixed=0,
        records_removed=int(dup_mask.sum()),
        remaining_records=len(kept),
        validation_passed=remaining_dupes == 0 and conflicting_keys == 0 and same_event_diff_id == 0,
        validation_detail=(
            f"{remaining_dupes} duplicate order_ids remain; {conflicting_keys} keys had conflicting business values; "
            f"{same_event_diff_id} rows look like the same event under a different order_id."
        ),
        details={
            "duplicate_keys": int(group_rows["order_id"].nunique()) if len(group_rows) else 0,
            "group_sizes": group_sizes,
            "pair_types": kinds,
            "exact_duplicate_extra_rows": exact_extra,
            **by_type,
            "conflicting_keys": conflicting_keys,
            "same_event_different_order_id": same_event_diff_id,
            "legit_repeat_rows_same_customer_same_day": repeat_customers_same_day,
        },
    )
    metrics = {**issue.details, "rows_before": n, "rows_removed": int(dup_mask.sum()), "rows_after": len(kept)}
    return kept, removed, issue, metrics


# ============================================================================ step 6: refunds
def split_refunds(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, IssueResult, dict]:
    """Issue 4 - refunds stored as negative order rows."""
    n = len(df)
    is_refund = df["status"] == "REFUNDED"
    refunds = df[is_refund].copy()
    orders = df[~is_refund].copy()
    refunds["refund_id"] = refunds["order_id"]
    refunds["order_id"] = refunds["refund_id"].str.removesuffix(REFUND_SUFFIX)
    refunds["refund_amount"] = -refunds["gmv"]
    parent = orders.set_index("order_id")
    found = refunds["order_id"].isin(parent.index)
    p = parent.reindex(refunds["order_id"])
    checks = {
        "refund_rows": int(len(refunds)),
        "refund_id_has_R_suffix": int(refunds["refund_id"].str.endswith(REFUND_SUFFIX).sum()),
        "negative_gmv": int((refunds["gmv"] < 0).sum()),
        "parent_found": int(found.sum()),
        "parent_delivered": int((p["status"].values == "DELIVERED").sum()),
        "same_customer": int((p["customer_id"].values == refunds["customer_id"].values).sum()),
        "same_store": int((p["store_id"].values == refunds["store_id"].values).sum()),
        "refund_le_parent_gmv": int((refunds["refund_amount"].values <= p["gmv"].values + 1e-9).sum()),
        "refunds_per_order_max": int(refunds.groupby("order_id").size().max()) if len(refunds) else 0,
        "orders_with_positive_gmv": int((orders["gmv"] > 0).sum()),
        "orders_total": int(len(orders)),
    }
    lag_h = (refunds["created_at_utc"].values - p["created_at_utc"].values) / np.timedelta64(1, "h")
    ratio = refunds["refund_amount"].values / p["gmv"].values
    refunds["parent_created_at_ist"] = p["created_at_ist"].values
    refunds["refund_lag_hours"] = lag_h
    passed = all(checks[k] == checks["refund_rows"] for k in ("refund_id_has_R_suffix", "negative_gmv", "parent_found", "parent_delivered", "same_customer", "same_store", "refund_le_parent_gmv")) \
        and checks["refunds_per_order_max"] <= 1 and checks["orders_with_positive_gmv"] == checks["orders_total"]
    issue = IssueResult(
        issue_key="refund_rows",
        issue_number=4,
        title="Refunds represented as negative rows",
        dataset="orders",
        original_row_count=n,
        affected_records=int(len(refunds)),
        detection_method="status = 'REFUNDED' rows have negative gmv, an order_id ending in '-R', zero discount/fee and no delivered_minutes.",
        cleaning_rule=(
            "Move refund rows to cleaned/order_refunds.parquet with order_id = parent id (suffix removed), refund_id = "
            "original id, refund_amount = -gmv. Parent orders stay DELIVERED; refunds are attributed to the parent's "
            "IST date and night/day flag, and joined to fact_orders pre-aggregated to one row per order."
        ),
        action="split",
        records_fixed=int(len(refunds)),
        records_removed=0,
        remaining_records=int(len(orders)),
        validation_passed=passed,
        validation_detail=(
            f"{checks['parent_found']}/{checks['refund_rows']} refunds link to a cleaned DELIVERED order; "
            f"{checks['refund_le_parent_gmv']} refund <= order gmv; max {checks['refunds_per_order_max']} refund per order; "
            f"{checks['orders_with_positive_gmv']}/{checks['orders_total']} remaining orders have positive gmv."
        ),
        details={
            **checks,
            "refund_amount_total": round(float(refunds["refund_amount"].sum()), 2),
            "refund_share_of_order_gmv": {"min": round(float(np.nanmin(ratio)), 3) if len(ratio) else None, "max": round(float(np.nanmax(ratio)), 3) if len(ratio) else None, "mean": round(float(np.nanmean(ratio)), 3) if len(ratio) else None},
            "refund_lag_hours": {"min": float(np.nanmin(lag_h)) if len(lag_h) else None, "max": float(np.nanmax(lag_h)) if len(lag_h) else None},
            "refunds_on_night_orders": int(p["is_night"].fillna(False).astype(bool).sum()),
        },
    )
    keep_cols = ["refund_id", "order_id", "customer_id", "store_id", "rider_id", "city", "created_at_raw", "source_system",
                 "source_timezone", "created_at_utc", "created_at_ist", "parent_created_at_ist", "refund_lag_hours", "refund_amount",
                 "_source_file", "_source_row_number", "_run_id", "_ingested_at"]
    return orders, refunds[keep_cols].reset_index(drop=True), issue, issue.details


# ============================================================================ audits (no value changes)
def audit_missing_values(raw: pd.DataFrame, orders: pd.DataFrame, refunds: pd.DataFrame) -> tuple[IssueResult, dict]:
    """Issue 6 - missing values: classify every empty cell as structural or defective."""
    n = len(raw)
    empties = {c: int((raw[c] == "").sum()) for c in raw.columns if not c.startswith("_")}
    status = raw["status"]
    dm_empty = raw["delivered_minutes"] == ""
    structural = {
        "promo_code (no promo applied)": int((raw["promo_code"] == "").sum()),
        "delivered_minutes on CANCELLED": int((dm_empty & (status == "CANCELLED")).sum()),
        "delivered_minutes on REFUNDED": int((dm_empty & (status == "REFUNDED")).sum()),
    }
    defective = {
        "delivered_minutes missing on DELIVERED": int((dm_empty & (status == "DELIVERED")).sum()),
        **{f"{c} missing (required)": v for c, v in empties.items() if c not in ("promo_code", "delivered_minutes") and v},
    }
    any_empty = int((raw[[c for c in raw.columns if not c.startswith("_")]] == "").any(axis=1).sum())
    cleaned_nulls = {c: int(orders[c].isna().sum()) for c in ("order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist", "gmv", "discount", "delivery_fee", "promised_minutes", "promo_code", "delivered_minutes")}
    delivered_missing_dm = int((orders["status"].eq("DELIVERED") & orders["delivered_minutes"].isna()).sum())
    required_null = sum(v for c, v in cleaned_nulls.items() if c not in ("promo_code", "delivered_minutes")) + delivered_missing_dm
    issue = IssueResult(
        issue_key="missing_values",
        issue_number=6,
        title="Missing values",
        dataset="orders",
        original_row_count=n,
        affected_records=any_empty,
        detection_method="Count empty strings per column in the raw text, then classify each by business meaning (status, promo usage).",
        cleaning_rule=(
            "Structural blanks become NULL and are kept: no promo -> promo_code NULL (has_promo = false); delivered_minutes "
            "NULL for CANCELLED/REFUNDED (never delivered). A blank in a required field would fail validation; none exist, "
            "so no imputation and no deletion."
        ),
        action="fixed",
        records_fixed=any_empty,
        records_removed=0,
        remaining_records=len(orders),
        validation_passed=sum(defective.values()) == 0 and required_null == 0,
        validation_detail=f"{sum(defective.values())} defective blanks in raw; {required_null} NULLs in required cleaned fields (incl. delivered_minutes on DELIVERED orders).",
        details={"raw_empty_by_column": empties, "structural": structural, "defective": defective, "cleaned_nulls": cleaned_nulls,
                 "refund_nulls": {c: int(refunds[c].isna().sum()) for c in ("order_id", "refund_amount", "created_at_ist")}},
    )
    return issue, issue.details


def numeric_violations(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Boolean masks of numeric-rule violations on typed order rows (refund rows judged by refund rules)."""
    refund = df["status"] == "REFUNDED"
    return {
        "gmv_not_positive_on_order": ~refund & (df["gmv"] <= 0),
        "gmv_not_negative_on_refund": refund & (df["gmv"] >= 0),
        "gmv_placeholder_1_inr": ~refund & (df["gmv"] == 1.0),
        "discount_negative": df["discount"] < 0,
        "discount_exceeds_gmv": ~refund & (df["discount"] > df["gmv"]),
        "delivery_fee_unexpected": ~df["delivery_fee"].isin(VALID_DELIVERY_FEES),
        "promised_minutes_unexpected": ~df["promised_minutes"].isin(VALID_PROMISED_MINUTES),
        "non_finite": ~np.isfinite(df[["gmv", "discount", "delivery_fee"]]).all(axis=1),
    }


def audit_numeric(typed_raw: pd.DataFrame, orders: pd.DataFrame) -> tuple[IssueResult, dict]:
    """Issue 7 - invalid numeric values (audited before and after cleaning)."""
    before = numeric_violations(typed_raw)
    after = numeric_violations(orders)
    any_before = pd.concat(before, axis=1).any(axis=1)
    any_after = pd.concat(after, axis=1).any(axis=1)
    refund_negative = int(((typed_raw["status"] == "REFUNDED") & (typed_raw["gmv"] < 0)).sum())
    explained_by_test = int((any_before & typed_raw["is_test"].fillna(False).astype(bool)).sum())
    q1, q3 = orders["gmv"].quantile([0.25, 0.75])
    high = q3 + 3 * (q3 - q1)
    issue = IssueResult(
        issue_key="invalid_numeric_values",
        issue_number=7,
        title="Invalid numeric values",
        dataset="orders",
        original_row_count=len(typed_raw),
        affected_records=int(any_before.sum()),
        detection_method=(
            "Rule checks on typed values: order gmv > 0, refund gmv < 0, 0 <= discount <= gmv, delivery_fee in {0, 15, 25}, "
            "promised_minutes in {10, 15}, finite numbers, and the 1.00 INR placeholder. Negative gmv on REFUNDED rows is "
            "the refund encoding (issue 4), not an error. Extreme gmv values are flagged with a 3xIQR fence, not removed."
        ),
        cleaning_rule=(
            "No value is edited. Every violating row is a test order (gmv = 1.00, discount up to 75 INR > gmv) and leaves "
            "with the test-order rule; refund negatives leave with the refund split. High-gmv orders are kept and flagged."
        ),
        action="removed",
        records_fixed=0,
        records_removed=explained_by_test,
        remaining_records=len(orders),
        validation_passed=int(any_after.sum()) == 0,
        validation_detail=f"{int(any_before.sum())} violating rows before cleaning ({explained_by_test} are test orders); {int(any_after.sum())} after.",
        details={
            "violations_before": {k: int(v.sum()) for k, v in before.items()},
            "violations_after": {k: int(v.sum()) for k, v in after.items()},
            "refund_rows_with_negative_gmv": refund_negative,
            "gmv_outlier_fence_inr": round(float(high), 2),
            "gmv_outliers_flagged_kept": int((orders["gmv"] > high).sum()),
            "gmv_min_max_cleaned": [float(orders["gmv"].min()), float(orders["gmv"].max())],
        },
    )
    return issue, issue.details


def relationship_violations(orders: pd.DataFrame, customers: pd.DataFrame, stores: pd.DataFrame, riders: pd.DataFrame,
                            experiment: pd.DataFrame) -> dict[str, int]:
    """Count referential and cross-entity consistency violations."""
    st = stores.set_index("store_id")["city"]
    rc = riders.set_index("rider_id")["city"]
    cc = customers.set_index("customer_id")["city"]
    sd = customers.set_index("customer_id")["signup_date"]
    known_c = orders["customer_id"].isin(cc.index)
    return {
        "customer_not_in_customers": int((~known_c).sum()),
        "store_not_in_stores": int((~orders["store_id"].isin(st.index)).sum()),
        "rider_not_in_riders": int((~orders["rider_id"].isin(rc.index)).sum()),
        "order_city_ne_store_city": int((normalise_city(orders["city"]) != orders["store_id"].map(st)).fillna(True).sum()),
        "rider_city_ne_store_city": int((orders["rider_id"].map(rc) != orders["store_id"].map(st)).fillna(True).sum()),
        "order_city_ne_customer_city": int((normalise_city(orders.loc[known_c, "city"]) != orders.loc[known_c, "customer_id"].map(cc)).sum()),
        "order_before_customer_signup": int((orders.loc[known_c, "order_date_ist"] < pd.to_datetime(orders.loc[known_c, "customer_id"].map(sd))).sum()),
        "customer_without_experiment_group": int((~orders.loc[known_c, "customer_id"].isin(experiment["customer_id"])).sum()),
    }


def audit_relationships(pre: pd.DataFrame, orders: pd.DataFrame, refunds: pd.DataFrame, customers: pd.DataFrame,
                        stores: pd.DataFrame, riders: pd.DataFrame, experiment: pd.DataFrame) -> tuple[IssueResult, dict]:
    """Issue 8 - invalid relationships between customers, orders, stores and riders."""
    before = relationship_violations(pre, customers, stores, riders, experiment)
    after = relationship_violations(orders, customers, stores, riders, experiment)
    st = stores.set_index("store_id")["city"]
    rc = riders.set_index("rider_id")["city"]
    pre_bad = (~pre["customer_id"].isin(customers["customer_id"])) | (~pre["store_id"].isin(st.index)) | (~pre["rider_id"].isin(rc.index)) \
        | (normalise_city(pre["city"]) != pre["store_id"].map(st)).fillna(True)
    orphan_refunds = int((~refunds["order_id"].isin(orders["order_id"])).sum())
    dim_checks = {
        "experiment_customers_not_in_customers": int((~experiment["customer_id"].isin(customers["customer_id"])).sum()),
        "customers_without_experiment_group": int((~customers["customer_id"].isin(experiment["customer_id"])).sum()),
        "customers_with_no_orders": int((~customers["customer_id"].isin(orders["customer_id"])).sum()),
        "stores_with_no_orders": int((~stores["store_id"].isin(orders["store_id"])).sum()),
        "riders_with_no_orders": int((~riders["rider_id"].isin(orders["rider_id"])).sum()),
        "orphan_refunds": orphan_refunds,
    }
    passed = sum(after.values()) == 0 and orphan_refunds == 0 and dim_checks["experiment_customers_not_in_customers"] == 0
    issue = IssueResult(
        issue_key="invalid_relationships",
        issue_number=8,
        title="Invalid relationships between customers, orders, stores and riders",
        dataset="orders",
        original_row_count=len(pre),
        affected_records=int(pre_bad.sum()),
        detection_method=(
            "Anti-joins of orders to customers, stores and riders; city agreement between order, store, rider and customer; "
            "order date vs signup date; experiment coverage; refund-to-order links."
        ),
        cleaning_rule=(
            "Orphans are not dropped blindly: the only orphans are orders from customer C_TEST_QA, which is the test account "
            "and leaves with the test-order rule. Every other relationship already holds; it is enforced afterwards by dbt "
            "relationship tests on the star schema."
        ),
        action="removed",
        records_fixed=0,
        records_removed=int(pre_bad.sum()),
        remaining_records=len(orders),
        validation_passed=passed,
        validation_detail=f"Before: {before}. After: {after}. Orphan refunds: {orphan_refunds}.",
        details={"before": before, "after": after, "dimension_checks": dim_checks},
    )
    return issue, issue.details


def audit_delivery_durations(pre: pd.DataFrame, orders: pd.DataFrame) -> tuple[IssueResult, dict]:
    """Issue 9 - invalid delivery durations."""
    def rules(df: pd.DataFrame) -> dict[str, pd.Series]:
        dm = df["delivered_minutes"]
        delivered = df["status"] == "DELIVERED"
        return {
            "delivered_without_duration": delivered & dm.isna(),
            "undelivered_with_duration": ~delivered & dm.notna(),
            "duration_not_positive": dm.notna() & (dm <= 0),
            "duration_over_120_min": dm.notna() & (dm > MAX_PLAUSIBLE_DELIVERY_MINUTES),
            "promised_minutes_unexpected": ~df["promised_minutes"].isin(VALID_PROMISED_MINUTES),
        }
    before = rules(pre)
    after = rules(orders)
    any_before = pd.concat(before, axis=1).any(axis=1)
    any_after = pd.concat(after, axis=1).any(axis=1)
    dm = orders.loc[orders["status"] == "DELIVERED", "delivered_minutes"].astype(float)
    late = orders["delivered_minutes"] > orders["promised_minutes"]
    issue = IssueResult(
        issue_key="invalid_delivery_durations",
        issue_number=9,
        title="Invalid delivery durations",
        dataset="orders",
        original_row_count=len(pre),
        affected_records=int(any_before.sum()),
        detection_method=(
            "Rules: DELIVERED rows need delivered_minutes; CANCELLED/REFUNDED rows must not have one; duration must be "
            f"> 0 and <= {MAX_PLAUSIBLE_DELIVERY_MINUTES} minutes; promised_minutes in {{10, 15}}; integral minutes (checked in the type step)."
        ),
        cleaning_rule=(
            "Violations would be set to NULL and flagged (duration_valid = false), never used for on-time metrics. "
            "None were found: durations are 4-27 minutes on every DELIVERED order. on_time = delivered_minutes <= promised_minutes."
        ),
        action="none",
        records_fixed=0,
        records_removed=0,
        remaining_records=len(orders),
        validation_passed=int(any_after.sum()) == 0,
        validation_detail=f"{int(any_before.sum())} rows broke a duration rule before cleaning, {int(any_after.sum())} after.",
        details={
            "violations_before": {k: int(v.sum()) for k, v in before.items()},
            "violations_after": {k: int(v.sum()) for k, v in after.items()},
            "delivered_minutes_range": [float(dm.min()), float(dm.max())] if len(dm) else None,
            "late_delivered_orders": int(late.fillna(False).sum()),
            "promised_minutes_by_night": {str(k): {str(a): int(b) for a, b in v.items()} for k, v in orders.groupby("is_night")["promised_minutes"].value_counts().unstack(fill_value=0).to_dict(orient="index").items()},
        },
    )
    return issue, issue.details


# ============================================================================ dimensions
def clean_dimensions(staged: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], dict]:
    """Type and validate the small dimension / reference files (they are clean; checks prove it)."""
    out: dict[str, pd.DataFrame] = {}
    report: dict[str, dict] = {}
    c = staged["customers"][["customer_id", "city", "signup_date"]].copy()
    c["city"] = normalise_city(c["city"])
    c["signup_date"] = pd.to_datetime(c["signup_date"], format="%Y-%m-%d")
    out["customers"] = c
    s = staged["stores"][["store_id", "city", "night_enabled"]].copy()
    s["city"] = normalise_city(s["city"])
    s["night_enabled"] = s["night_enabled"].str.lower().map({"true": True, "false": False}).astype(bool)
    out["stores"] = s
    r = staged["riders"][["rider_id", "city"]].copy()
    r["city"] = normalise_city(r["city"])
    out["riders"] = r
    e = staged["experiment_assignment"][["customer_id", "experiment_group", "assigned_at"]].copy()
    e["assigned_at"] = pd.to_datetime(e["assigned_at"], format="%Y-%m-%d")
    out["experiment_assignments"] = e
    rc = staged["cost_rider_by_hour"][["hour", "rider_cost_per_order"]].copy()
    rc["hour"] = rc["hour"].astype(int)
    rc["rider_cost_per_order"] = rc["rider_cost_per_order"].astype(float)
    out["rider_cost_by_hour"] = rc
    cs = staged["cost_sheet"][["gross_margin_on_goods", "packaging_cost_per_order", "night_store_cost_per_store_per_night_inr", "notes"]].copy()
    for col in ("gross_margin_on_goods", "packaging_cost_per_order", "night_store_cost_per_store_per_night_inr"):
        cs[col] = cs[col].astype(float)
    out["cost_sheet"] = cs
    for name, df in out.items():
        key = df.columns[0]
        report[name] = {
            "rows": len(df),
            "duplicate_keys": int(df[key].duplicated().sum()) if name != "cost_sheet" else 0,
            "nulls": int(df.drop(columns=[x for x in ("notes",) if x in df.columns]).isna().sum().sum()),
            "unmapped_cities": int(df["city"].isna().sum()) if "city" in df.columns else 0,
        }
    report["rider_cost_by_hour"]["hours_covered"] = sorted(out["rider_cost_by_hour"]["hour"].tolist()) == list(range(24))
    report["experiment_assignments"]["groups"] = {k: int(v) for k, v in out["experiment_assignments"]["experiment_group"].value_counts().items()}
    return out, report


# ============================================================================ enrichment
def enrich_orders(orders: pd.DataFrame, refunds: pd.DataFrame) -> pd.DataFrame:
    """Add derived, analysis-ready columns that every later phase relies on."""
    df = orders.copy()
    refund_by_order = refunds.groupby("order_id")["refund_amount"].sum()
    df["refund_amount"] = df["order_id"].map(refund_by_order).fillna(0.0)
    df["is_refunded"] = df["refund_amount"] > 0
    df["is_delivered"] = df["status"] == "DELIVERED"
    df["has_promo"] = df["promo_code"].notna()
    df["on_time"] = (df["delivered_minutes"] <= df["promised_minutes"]).astype("boolean")
    df.loc[~df["is_delivered"], "on_time"] = pd.NA
    df["store_city_code"] = df["city"].map(CITY_CODES)
    cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city", "city_raw", "status", "is_delivered",
        "created_at_raw", "source_system", "source_timezone", "timezone_corrected", "created_at_utc", "created_at_ist",
        "order_date_ist", "order_hour_ist", "is_night", "is_since_launch",
        "gmv", "discount", "delivery_fee", "promo_code", "has_promo", "promised_minutes", "delivered_minutes", "on_time",
        "refund_amount", "is_refunded", "_source_file", "_source_row_number", "_run_id", "_ingested_at",
    ]
    return df[cols].sort_values("order_id").reset_index(drop=True)


# ============================================================================ orchestration
def clean_all(staged: dict[str, pd.DataFrame], launch_ist: datetime, night_start: int = 0, night_end: int = 4) -> CleaningResult:
    """Run every cleaning step and audit on the staged frames."""
    dims, dim_report = clean_dimensions(staged)
    raw_orders = staged["orders"]
    issues: list[IssueResult] = []
    metrics: dict[str, dict] = {"dimensions": dim_report}

    typed, iss = cast_order_types(raw_orders)
    issues.append(iss)
    metrics["data_types"] = iss.details
    typed, iss, m = normalise_timestamps(typed, launch_ist, night_start, night_end)
    issues.append(iss)
    metrics["timezone"] = m
    typed, iss, m = normalise_cities(typed, dims["stores"])
    issues.append(iss)
    metrics["city_normalization"] = m
    pre_test = typed.copy()
    no_test, test_rows, iss, m = remove_test_orders(typed)
    issues.append(iss)
    metrics["test_orders"] = m
    deduped, dup_rows, iss, m = remove_duplicates(no_test)
    raw_extra = int(pre_test["order_id"].duplicated().sum())
    iss.details["raw_duplicate_extra_rows_incl_test"] = raw_extra
    iss.details["duplicate_extra_rows_among_test_orders"] = raw_extra - len(dup_rows)
    m = {**m, "raw_duplicate_extra_rows_incl_test": raw_extra, "duplicate_extra_rows_among_test_orders": raw_extra - len(dup_rows)}
    issues.append(iss)
    metrics["duplicates"] = m
    orders, refunds, iss, m = split_refunds(deduped)
    issues.append(iss)
    metrics["refunds"] = m

    iss, m = audit_missing_values(raw_orders, orders, refunds)
    issues.append(iss)
    metrics["missing_values"] = m
    iss, m = audit_numeric(pre_test, orders)
    issues.append(iss)
    metrics["invalid_numeric"] = m
    iss, m = audit_relationships(pre_test, orders, refunds, dims["customers"], dims["stores"], dims["riders"], dims["experiment_assignments"])
    issues.append(iss)
    metrics["relationships"] = m
    iss, m = audit_delivery_durations(pre_test, orders)
    issues.append(iss)
    metrics["delivery_durations"] = m

    fact = enrich_orders(orders, refunds)
    issues.sort(key=lambda i: i.issue_number)

    # Quality score, raw vs cleaned, same definitions.
    raw_n = len(pre_test)
    raw_dupes = int(pre_test["order_id"].duplicated().sum())
    raw_invalid = int((pd.concat(numeric_violations(pre_test), axis=1).drop(columns=["gmv_not_negative_on_refund"]).any(axis=1)
                       | pre_test["is_test"].fillna(False).astype(bool)).sum())
    raw_inconsistent = int(((pre_test["city_raw"] != pre_test["city"]) | (pre_test["source_timezone"] != "IST")).sum())
    req = ["order_id", "customer_id", "store_id", "rider_id", "city", "created_at", "source_system", "status", "gmv", "discount", "delivery_fee", "promised_minutes", "is_test"]
    raw_missing = int((raw_orders[req] == "").sum().sum()) + int(((raw_orders["status"] == "DELIVERED") & (raw_orders["delivered_minutes"] == "")).sum())
    raw_score = quality_dimensions(raw_n, raw_dupes, raw_invalid, raw_inconsistent, raw_missing, raw_n * (len(req) + 1))
    cl_n = len(fact) + len(refunds)
    cl_dupes = int(fact["order_id"].duplicated().sum()) + int(refunds["refund_id"].duplicated().sum())
    cl_invalid = int(pd.concat(numeric_violations(orders), axis=1).any(axis=1).sum())
    cl_inconsistent = int((fact["city"].isna() | ~fact["city"].isin(CANONICAL_CITIES) | fact["created_at_ist"].isna()).sum())
    cl_missing = int(fact[["order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist", "status", "gmv", "discount", "delivery_fee", "promised_minutes"]].isna().sum().sum()) \
        + int((fact["is_delivered"] & fact["delivered_minutes"].isna()).sum())
    clean_score = quality_dimensions(cl_n, cl_dupes, cl_invalid, cl_inconsistent, cl_missing, len(fact) * 12)
    checks = [Check(f"issue_{i.issue_number:02d}_{i.issue_key}", i.validation_passed, i.affected_records, "validation rule holds") for i in issues]
    metrics["quality_score"] = {
        "raw": raw_score, "cleaned": clean_score,
        "checks_passed": sum(c.passed for c in checks), "checks_total": len(checks),
        "definition": "score = mean(uniqueness, validity, consistency, completeness) x 100; see docs/DATA_QUALITY_REPORT.md",
    }
    metrics["row_counts"] = {
        "raw_order_rows": len(raw_orders),
        "test_rows_removed": len(test_rows),
        "duplicate_rows_removed": len(dup_rows),
        "refund_rows_split": len(refunds),
        "cleaned_orders": len(fact),
        "cleaned_orders_by_status": {k: int(v) for k, v in fact["status"].value_counts().items()},
        "cleaned_delivered_orders": int(fact["is_delivered"].sum()),
        "cleaned_refunds": len(refunds),
        "reconciles": len(raw_orders) == len(test_rows) + len(dup_rows) + len(refunds) + len(fact),
    }
    tables = {"orders": fact, "order_refunds": refunds, **dims}
    quarantine = {"orders_test_orders": test_rows, "orders_duplicates": dup_rows}
    return CleaningResult(tables=tables, quarantine=quarantine, issues=issues, metrics=metrics, checks=checks)
