# Data Quality Report: Zippto Night Owl v1.1

_Generated from pipeline run `f1bf016d-2c3f-4c7b-a333-daa90db31505` (pipeline 1.0.0, finished 2026-12-21 18:46:13.187897+00:00). Regenerate with `python -m app.services.report_service` after a pipeline run. Every figure below is read from the run's stored results; none is typed by hand._

## 1. Summary

| Measure | Rows |
|---|---|
| Raw order rows (orders.csv) | 340,249 |
| Test orders quarantined | 917 |
| Duplicate rows quarantined | 3,685 |
| Refund rows split into order_refunds | 10,005 |
| Cleaned orders (one row per order) | 325,642 |
|   of which DELIVERED | 316,981 |
|   of which CANCELLED | 8,661 |
| Cleaned refunds | 10,005 |
| Reconciles (raw = test + duplicates + refunds + orders) | True |

| Dimension | Raw | Cleaned |
|---|---|---|
| uniqueness | 0.9891 | 1.0000 |
| validity | 0.9973 | 1.0000 |
| consistency | 0.4884 | 1.0000 |
| completeness | 1.0000 | 1.0000 |
| **Score (0-100)** | **86.87** | **100.0** |

Validation checks passed: **10 / 10**. Score = mean of the four dimensions x 100. Uniqueness = 1 - duplicate rows / rows; validity = 1 - rows breaking a numeric, test-order, relationship or duration rule / rows; consistency = 1 - rows with a non-canonical city or a non-IST timestamp / rows; completeness = 1 - missing required cells / required cells (structural blanks such as 'no promo' are not counted as missing). The raw score is low mainly on consistency: almost half of the raw rows have a non-canonical city spelling or a UTC timestamp.

## 2. Source files

| Dataset | File | Rows | Columns | Type errors | Status | SHA-256 (12) |
|---|---|---|---|---|---|---|
| cost_rider_by_hour | cost_rider_by_hour.csv | 24 | 2 | 0 | SKIPPED | 4f8ba6517b8b |
| cost_sheet | cost_sheet.json | 1 | 4 | 0 | SKIPPED | fc6edd8559a5 |
| customers | customers.csv | 42,000 | 3 | 0 | SKIPPED | 27f8a912c857 |
| experiment_assignment | experiment_assignment.csv | 42,000 | 3 | 0 | SKIPPED | 93f293de82d9 |
| orders | orders.csv | 340,249 | 15 | 0 | SKIPPED | edc4f4fe3445 |
| riders | riders.csv | 240 | 2 | 0 | SKIPPED | 08f1467ad0ae |
| stores | stores.csv | 28 | 3 | 0 | SKIPPED | 1cb786716e2d |

Raw files are extracted once into `data/raw/night_owl_v1.1/`, set read-only, and never overwritten (a different file under the same name makes the pipeline stop). Ingestion re-uses staging when the checksum is unchanged.

## 3. Issue register

| # | Issue | Original rows | Affected | Action | Fixed | Removed | Remaining | Validation |
|---|---|---|---|---|---|---|---|---|
| 1 | Duplicate order records | 339,332 | 7,370 | removed | 0 | 3,685 | 335,647 | PASS |
| 2 | Inconsistent city spellings | 340,249 | 102,359 | fixed | 102,359 | 0 | 340,249 | PASS |
| 3 | Mixed UTC and IST timestamps | 340,249 | 102,224 | fixed | 102,224 | 0 | 340,249 | PASS |
| 4 | Refunds represented as negative rows | 335,647 | 10,005 | split | 10,005 | 0 | 325,642 | PASS |
| 5 | Test orders | 340,249 | 917 | removed | 0 | 917 | 339,332 | PASS |
| 6 | Missing values | 340,249 | 282,509 | fixed | 282,509 | 0 | 325,642 | PASS |
| 7 | Invalid numeric values | 340,249 | 917 | removed | 0 | 917 | 325,642 | PASS |
| 8 | Invalid relationships between customers, orders, stores and riders | 340,249 | 917 | removed | 0 | 917 | 325,642 | PASS |
| 9 | Invalid delivery durations | 340,249 | 0 | none | 0 | 0 | 325,642 | PASS |
| 10 | Inconsistent data types | 340,249 | 326,968 | fixed | 326,968 | 0 | 340,249 | PASS |

'Original rows' is the row count the step received (steps run in order: types, timezones, cities, test orders, duplicates, refunds; the last four issues are audits over the whole flow). 'Removed' rows are moved to `data/quarantine/`, never deleted. The 917 rows under issues 7 and 8 are the same 917 test orders as issue 5: every invalid numeric value and every orphan customer belongs to a test order, so they are removed once, by the test-order rule. A file status of SKIPPED means its checksum matched an earlier successful ingestion and staging was reused.

### Data-quality answers from questions.md

| Question | Answer | Source |
|---|---|---|
| Q1. Delivered orders after cleaning (all 16 weeks) | 316,981 | row_counts.cleaned_orders_by_status |
| Q10. Duplicate order rows removed | 3,685 | duplicates.rows_removed (3,702 if the 17 repeated test rows are counted too) |
| Q11. Raw rows stamped in UTC | 102,224 | timezone.raw_utc_rows (all raw rows, incl. test, duplicate and refund rows) |

The business questions (Q2-Q9, Q12) belong to Phase 2 and are not answered here.

### Issue 1: Duplicate order records

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 339,332 |
| Affected records | 7,370 |
| Action | removed |
| Records fixed | 0 |
| Records removed | 3,685 |
| Remaining records | 335,647 |
| Validation | PASS |

**Detection method.** Business key = order_id (system-generated; refunds use their own '<order_id>-R' id). Rows sharing a key were compared on every business column after timezone and city normalisation. Each pair is either an exact copy, a copy with a different city spelling, or the same order exported by both app (IST) and legacy_pos (UTC).

**Cleaning rule.** Keep one row per order_id: prefer the app record (native IST, no conversion needed), then the earliest source row. Removed copies go to data/quarantine/orders_duplicates.parquet. Pairs whose business values conflict would be flagged and kept for review instead (none found). Repeat purchases have distinct order_ids and are never merged.

**Validation result.** 0 duplicate order_ids remain; 0 keys had conflicting business values; 0 rows look like the same event under a different order_id.

<details><summary>Run details (JSON)</summary>

```json
{
  "duplicate_keys": 3685,
  "group_sizes": {
    "2": 3685
  },
  "pair_types": {
    "exact_copy": 1127,
    "city_spelling_only": 1015,
    "cross_system_utc_vs_ist": 774,
    "cross_system_and_city": 769
  },
  "exact_duplicate_extra_rows": 1127,
  "order_rows_removed": 3562,
  "refund_rows_removed": 123,
  "conflicting_keys": 0,
  "same_event_different_order_id": 0,
  "legit_repeat_rows_same_customer_same_day": 31516,
  "raw_duplicate_extra_rows_incl_test": 3702,
  "duplicate_extra_rows_among_test_orders": 17
}
```
</details>

### Issue 2: Inconsistent city spellings

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 102,359 |
| Action | fixed |
| Records fixed | 102,359 |
| Records removed | 0 |
| Remaining records | 340,249 |
| Validation | PASS |

**Detection method.** Distinct-value profile of orders.city: 13 spellings for 4 cities (old names Bombay/Bangalore/Gurgaon, abbreviations BLR/Hyd, lower case, trailing spaces). Dimension files use exactly 4 canonical names.

**Cleaning rule.** Trim, lower-case, then map through an explicit alias table to Bengaluru, Mumbai, Gurugram or Hyderabad. Unknown spellings stay NULL and fail validation (none found). Raw text kept in city_raw.

**Validation result.** 0 unmapped values; 0 rows whose normalised city differs from their store's city.

<details><summary>Run details (JSON)</summary>

```json
{
  "raw_distinct_values": 13,
  "canonical_values": 4,
  "unmapped": 0,
  "mismatch_vs_store_city": 0
}
```
</details>

### Issue 3: Mixed UTC and IST timestamps

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 102,224 |
| Action | fixed |
| Records fixed | 102,224 |
| Records removed | 0 |
| Remaining records | 340,249 |
| Validation | PASS |

**Detection method.** Text pattern + source system: every legacy_pos row is ISO-8601 with a 'Z' (UTC) suffix and every app row is a naive 'YYYY-MM-DD HH:MM:SS' local time. Confirmed by (a) orders logged by both systems, whose raw clocks differ by exactly 330 minutes, and (b) hour-of-day profiles of the two systems, which only line up after adding +05:30 to legacy_pos.

**Cleaning rule.** created_at_utc = raw time for UTC rows, raw time - 05:30 for IST rows; created_at_ist = created_at_utc + 05:30 (Asia/Kolkata has no DST). created_at_raw and source_timezone are kept on every row. Night = IST hour in [00:00, 04:00); since launch = created_at_ist >= 2026-09-28 00:00 IST.

**Validation result.** 0 rows with an unclassifiable timestamp; 0 format/source conflicts; 1497/1497 cross-system duplicate pairs agree to the second after conversion; max hour-share gap between systems 5.73% before vs 0.28% after conversion.

<details><summary>Run details (JSON)</summary>

```json
{
  "raw_utc_rows": 102224,
  "raw_ist_rows": 238025,
  "unclassified_rows": 0,
  "format_source_conflicts": 0,
  "cross_system_pairs": 1497,
  "cross_system_pairs_agreeing": 1497,
  "raw_clock_gap_minutes_in_pairs": [
    330
  ],
  "hour_share_max_gap_before": 0.05726,
  "hour_share_max_gap_after": 0.0028,
  "legacy_rows_night_if_left_naive": 7504,
  "legacy_rows_night_after_conversion": 10206,
  "rows_whose_night_flag_changes": 17710,
  "rows_whose_date_changes": 10423
}
```
</details>

### Issue 4: Refunds represented as negative rows

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 335,647 |
| Affected records | 10,005 |
| Action | split |
| Records fixed | 10,005 |
| Records removed | 0 |
| Remaining records | 325,642 |
| Validation | PASS |

**Detection method.** status = 'REFUNDED' rows have negative gmv, an order_id ending in '-R', zero discount/fee and no delivered_minutes.

**Cleaning rule.** Move refund rows to cleaned/order_refunds.parquet with order_id = parent id (suffix removed), refund_id = original id, refund_amount = -gmv. Parent orders stay DELIVERED; refunds are attributed to the parent's IST date and night/day flag, and joined to fact_orders pre-aggregated to one row per order.

**Validation result.** 10005/10005 refunds link to a cleaned DELIVERED order; 10005 refund <= order gmv; max 1 refund per order; 325642/325642 remaining orders have positive gmv.

<details><summary>Run details (JSON)</summary>

```json
{
  "refund_rows": 10005,
  "refund_id_has_R_suffix": 10005,
  "negative_gmv": 10005,
  "parent_found": 10005,
  "parent_delivered": 10005,
  "same_customer": 10005,
  "same_store": 10005,
  "refund_le_parent_gmv": 10005,
  "refunds_per_order_max": 1,
  "orders_with_positive_gmv": 325642,
  "orders_total": 325642,
  "refund_amount_total": 3374553.45,
  "refund_share_of_order_gmv": {
    "min": 0.2,
    "max": 1.0,
    "mean": 0.6
  },
  "refund_lag_hours": {
    "min": 6.0,
    "max": 6.0
  },
  "refunds_on_night_orders": 1357
}
```
</details>

### Issue 5: Test orders

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 917 |
| Action | removed |
| Records fixed | 0 |
| Records removed | 917 |
| Remaining records | 339,332 |
| Validation | PASS |

**Detection method.** Union of three independent signals: is_test = True, order_id starting with 'T', customer_id = 'C_TEST_QA'. Cross-checked with the 1.00 INR placeholder GMV (all test rows have gmv = 1.0, no real order does).

**Cleaning rule.** Move matching rows to data/quarantine/orders_test_orders.parquet; exclude from cleaned orders and all analytics.

**Validation result.** 0 remaining rows carry any test signal; the three signals agree on 917 of 917 rows.

<details><summary>Run details (JSON)</summary>

```json
{
  "signals": {
    "is_test_flag": 917,
    "order_id_T_prefix": 917,
    "customer_C_TEST_QA": 917,
    "gmv_placeholder_1_inr": 917,
    "all_three_signals_agree": 917,
    "any_signal": 917
  },
  "test_status": {
    "DELIVERED": 886,
    "CANCELLED": 31
  },
  "test_by_city": {
    "Bengaluru": 322,
    "Mumbai": 280,
    "Gurugram": 182,
    "Hyderabad": 133
  },
  "test_night_rows": 84
}
```
</details>

### Issue 6: Missing values

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 282,509 |
| Action | fixed |
| Records fixed | 282,509 |
| Records removed | 0 |
| Remaining records | 325,642 |
| Validation | PASS |

**Detection method.** Count empty strings per column in the raw text, then classify each by business meaning (status, promo usage).

**Cleaning rule.** Structural blanks become NULL and are kept: no promo -> promo_code NULL (has_promo = false); delivered_minutes NULL for CANCELLED/REFUNDED (never delivered). A blank in a required field would fail validation; none exist, so no imputation and no deletion.

**Validation result.** 0 defective blanks in raw; 0 NULLs in required cleaned fields (incl. delivered_minutes on DELIVERED orders).

<details><summary>Run details (JSON)</summary>

```json
{
  "raw_empty_by_column": {
    "order_id": 0,
    "customer_id": 0,
    "store_id": 0,
    "rider_id": 0,
    "city": 0,
    "created_at": 0,
    "source_system": 0,
    "status": 0,
    "gmv": 0,
    "discount": 0,
    "delivery_fee": 0,
    "promo_code": 280899,
    "promised_minutes": 0,
    "delivered_minutes": 18921,
    "is_test": 0
  },
  "structural": {
    "promo_code (no promo applied)": 280899,
    "delivered_minutes on CANCELLED": 8793,
    "delivered_minutes on REFUNDED": 10128
  },
  "defective": {
    "delivered_minutes missing on DELIVERED": 0
  },
  "cleaned_nulls": {
    "order_id": 0,
    "customer_id": 0,
    "store_id": 0,
    "rider_id": 0,
    "city": 0,
    "created_at_ist": 0,
    "gmv": 0,
    "discount": 0,
    "delivery_fee": 0,
    "promised_minutes": 0,
    "promo_code": 267070,
    "delivered_minutes": 8661
  },
  "refund_nulls": {
    "order_id": 0,
    "refund_amount": 0,
    "created_at_ist": 0
  }
}
```
</details>

### Issue 7: Invalid numeric values

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 917 |
| Action | removed |
| Records fixed | 0 |
| Records removed | 917 |
| Remaining records | 325,642 |
| Validation | PASS |

**Detection method.** Rule checks on typed values: order gmv > 0, refund gmv < 0, 0 <= discount <= gmv, delivery_fee in {0, 15, 25}, promised_minutes in {10, 15}, finite numbers, and the 1.00 INR placeholder. Negative gmv on REFUNDED rows is the refund encoding (issue 4), not an error. Extreme gmv values are flagged with a 3xIQR fence, not removed.

**Cleaning rule.** No value is edited. Every violating row is a test order (gmv = 1.00, discount up to 75 INR > gmv) and leaves with the test-order rule; refund negatives leave with the refund split. High-gmv orders are kept and flagged.

**Validation result.** 917 violating rows before cleaning (917 are test orders); 0 after.

<details><summary>Run details (JSON)</summary>

```json
{
  "violations_before": {
    "gmv_not_positive_on_order": 0,
    "gmv_not_negative_on_refund": 0,
    "gmv_placeholder_1_inr": 917,
    "discount_negative": 0,
    "discount_exceeds_gmv": 171,
    "delivery_fee_unexpected": 0,
    "promised_minutes_unexpected": 0,
    "non_finite": 0
  },
  "violations_after": {
    "gmv_not_positive_on_order": 0,
    "gmv_not_negative_on_refund": 0,
    "gmv_placeholder_1_inr": 0,
    "discount_negative": 0,
    "discount_exceeds_gmv": 0,
    "delivery_fee_unexpected": 0,
    "promised_minutes_unexpected": 0,
    "non_finite": 0
  },
  "refund_rows_with_negative_gmv": 10128,
  "gmv_outlier_fence_inr": 1647.5,
  "gmv_outliers_flagged_kept": 1662,
  "gmv_min_max_cleaned": [
    53.51,
    4088.4
  ]
}
```
</details>

### Issue 8: Invalid relationships between customers, orders, stores and riders

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 917 |
| Action | removed |
| Records fixed | 0 |
| Records removed | 917 |
| Remaining records | 325,642 |
| Validation | PASS |

**Detection method.** Anti-joins of orders to customers, stores and riders; city agreement between order, store, rider and customer; order date vs signup date; experiment coverage; refund-to-order links.

**Cleaning rule.** Orphans are not dropped blindly: the only orphans are orders from customer C_TEST_QA, which is the test account and leaves with the test-order rule. Every other relationship already holds; it is enforced afterwards by dbt relationship tests on the star schema.

**Validation result.** Before: {'customer_not_in_customers': 917, 'store_not_in_stores': 0, 'rider_not_in_riders': 0, 'order_city_ne_store_city': 0, 'rider_city_ne_store_city': 0, 'order_city_ne_customer_city': 0, 'order_before_customer_signup': 0, 'customer_without_experiment_group': 0}. After: {'customer_not_in_customers': 0, 'store_not_in_stores': 0, 'rider_not_in_riders': 0, 'order_city_ne_store_city': 0, 'rider_city_ne_store_city': 0, 'order_city_ne_customer_city': 0, 'order_before_customer_signup': 0, 'customer_without_experiment_group': 0}. Orphan refunds: 0.

<details><summary>Run details (JSON)</summary>

```json
{
  "before": {
    "customer_not_in_customers": 917,
    "store_not_in_stores": 0,
    "rider_not_in_riders": 0,
    "order_city_ne_store_city": 0,
    "rider_city_ne_store_city": 0,
    "order_city_ne_customer_city": 0,
    "order_before_customer_signup": 0,
    "customer_without_experiment_group": 0
  },
  "after": {
    "customer_not_in_customers": 0,
    "store_not_in_stores": 0,
    "rider_not_in_riders": 0,
    "order_city_ne_store_city": 0,
    "rider_city_ne_store_city": 0,
    "order_city_ne_customer_city": 0,
    "order_before_customer_signup": 0,
    "customer_without_experiment_group": 0
  },
  "dimension_checks": {
    "experiment_customers_not_in_customers": 0,
    "customers_without_experiment_group": 0,
    "customers_with_no_orders": 1598,
    "stores_with_no_orders": 0,
    "riders_with_no_orders": 0,
    "orphan_refunds": 0
  }
}
```
</details>

### Issue 9: Invalid delivery durations

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 0 |
| Action | none |
| Records fixed | 0 |
| Records removed | 0 |
| Remaining records | 325,642 |
| Validation | PASS |

**Detection method.** Rules: DELIVERED rows need delivered_minutes; CANCELLED/REFUNDED rows must not have one; duration must be > 0 and <= 120 minutes; promised_minutes in {10, 15}; integral minutes (checked in the type step).

**Cleaning rule.** Violations would be set to NULL and flagged (duration_valid = false), never used for on-time metrics. None were found: durations are 4-27 minutes on every DELIVERED order. on_time = delivered_minutes <= promised_minutes.

**Validation result.** 0 rows broke a duration rule before cleaning, 0 after.

<details><summary>Run details (JSON)</summary>

```json
{
  "violations_before": {
    "delivered_without_duration": 0,
    "undelivered_with_duration": 0,
    "duration_not_positive": 0,
    "duration_over_120_min": 0,
    "promised_minutes_unexpected": 0
  },
  "violations_after": {
    "delivered_without_duration": 0,
    "undelivered_with_duration": 0,
    "duration_not_positive": 0,
    "duration_over_120_min": 0,
    "promised_minutes_unexpected": 0
  },
  "delivered_minutes_range": [
    4.0,
    27.0
  ],
  "late_delivered_orders": 101995,
  "promised_minutes_by_night": {
    "False": {
      "10": 295046,
      "15": 0
    },
    "True": {
      "10": 0,
      "15": 30596
    }
  }
}
```
</details>

### Issue 10: Inconsistent data types

| Field | Value |
|---|---|
| Dataset | orders |
| Original row count | 340,249 |
| Affected records | 326,968 |
| Action | fixed |
| Records fixed | 326,968 |
| Records removed | 0 |
| Remaining records | 340,249 |
| Validation | PASS |

**Detection method.** Schema discovery on the raw text: every column arrives as a string; delivered_minutes holds integer minutes written as floats ('9.0'); is_test is the text 'True'/'False'; created_at uses two textual formats ('YYYY-MM-DD HH:MM:SS' and 'YYYY-MM-DDTHH:MM:SSZ'); empty strings stand for NULL.

**Cleaning rule.** Cast gmv/discount/delivery_fee to float64, promised_minutes and delivered_minutes to nullable Int64 (only when the float is integral), is_test to boolean, empty promo_code/delivered_minutes to NULL. Timestamp formats are unified in the timezone step. Cast failures would be counted, not coerced silently.

**Validation result.** 0 cast failures across all columns; 0 non-integral delivered_minutes values.

<details><summary>Run details (JSON)</summary>

```json
{
  "delivered_minutes_float_coded": 321328,
  "created_at_iso_z_format": 102224,
  "is_test_text_booleans": 340249,
  "cast_failures": {
    "gmv": 0,
    "discount": 0,
    "delivery_fee": 0,
    "promised_minutes": 0,
    "delivered_minutes": 0,
    "is_test": 0
  },
  "target_dtypes": {
    "gmv": "float64",
    "discount": "float64",
    "delivery_fee": "float64",
    "promised_minutes": "Int64",
    "delivered_minutes": "Int64",
    "is_test": "boolean",
    "promo_code": "string"
  }
}
```
</details>

## 4. Supporting tables

### City normalisation map

| Raw value | Canonical | Rows | Changed |
|---|---|---|---|
| 'Bengaluru' | Bengaluru | 80,300 | False |
| 'bengaluru ' | Bengaluru | 11,624 | True |
| 'Bangalore' | Bengaluru | 11,578 | True |
| 'BLR' | Bengaluru | 11,501 | True |
| 'Gurugram' | Gurugram | 42,640 | False |
| 'Gurgaon' | Gurugram | 9,228 | True |
| 'gurugram' | Gurugram | 9,088 | True |
| 'Hyderabad' | Hyderabad | 42,111 | False |
| 'hyderabad ' | Hyderabad | 9,041 | True |
| 'Hyd' | Hyderabad | 9,035 | True |
| 'Mumbai' | Mumbai | 72,839 | False |
| 'Bombay' | Mumbai | 15,687 | True |
| 'mumbai' | Mumbai | 15,577 | True |

### Timezone evidence

| Evidence | Value |
|---|---|
| Raw rows stamped UTC (legacy_pos, 'Z' suffix) | 102,224 |
| Raw rows stamped IST (app, naive) | 238,025 |
| Rows that match neither pattern | 0 |
| Orders logged by both systems | 1,497 |
|   ...whose instants agree after conversion | 1,497 |
|   ...raw clock gap within those pairs (minutes) | [330] |
| Max hour-of-day share gap app vs legacy, before | 5.73% |
| Max hour-of-day share gap app vs legacy, after | 0.28% |
| legacy_pos rows that are night only if UTC is misread as IST | 7,504 |
| legacy_pos rows that are really night (IST) | 10,206 |
| Rows whose night/day flag changes after conversion | 17,710 |
| Rows whose calendar date changes after conversion | 10,423 |

### Duplicate pairs by type

| Pair type | Keys |
|---|---|
| exact_copy | 1,127 |
| city_spelling_only | 1,015 |
| cross_system_utc_vs_ist | 774 |
| cross_system_and_city | 769 |

Duplicate extra rows in the raw file: 3,702, of which 17 belong to test orders (they leave with the test-order rule) and 3,685 are removed by the duplicate rule (3,562 order rows, 123 refund rows). Legitimate repeat purchases kept: 31,516 order rows belong to a customer who ordered more than once on the same day, each with its own order_id.

### Test-order signals

| Signal | Rows |
|---|---|
| is_test_flag | 917 |
| order_id_T_prefix | 917 |
| customer_C_TEST_QA | 917 |
| gmv_placeholder_1_inr | 917 |
| all_three_signals_agree | 917 |
| any_signal | 917 |

### Refund validation

| Check | Value |
|---|---|
| refund_rows | 10,005 |
| refund_id_has_R_suffix | 10,005 |
| negative_gmv | 10,005 |
| parent_found | 10,005 |
| parent_delivered | 10,005 |
| same_customer | 10,005 |
| same_store | 10,005 |
| refund_le_parent_gmv | 10,005 |
| refunds_per_order_max | 1 |
| orders_with_positive_gmv | 325,642 |
| orders_total | 325,642 |
| refund_amount_total | 3374553.45 |
| refunds_on_night_orders | 1,357 |
| refund_share_of_order_gmv | {'min': 0.2, 'max': 1.0, 'mean': 0.6} |
| refund_lag_hours | {'min': 6.0, 'max': 6.0} |

### Missing values

| Column | Empty in raw |
|---|---|
| order_id | 0 |
| customer_id | 0 |
| store_id | 0 |
| rider_id | 0 |
| city | 0 |
| created_at | 0 |
| source_system | 0 |
| status | 0 |
| gmv | 0 |
| discount | 0 |
| delivery_fee | 0 |
| promo_code | 280,899 |
| promised_minutes | 0 |
| delivered_minutes | 18,921 |
| is_test | 0 |

| Classification | Cells |
|---|---|
| structural: promo_code (no promo applied) | 280,899 |
| structural: delivered_minutes on CANCELLED | 8,793 |
| structural: delivered_minutes on REFUNDED | 10,128 |
| defective: delivered_minutes missing on DELIVERED | 0 |

## 5. Business definitions applied

* **Night** = order placed 00:00:00 to 03:59:59 IST (`is_night`). Everything else is day.
* **Since launch** = order placed on or after 2026-09-28 00:00 IST (`is_since_launch`).
* Refunds are attributed to the parent order's IST date and night/day flag, not the refund timestamp (refund rows are stamped exactly 6 hours after the order).
* Delivered orders only for business metrics (`is_delivered`); cancelled orders remain in `fact_orders` for completeness.

## 6. Stage timings

| Stage | Status | Seconds |
|---|---|---|
| acquire | SUCCESS | 0.23 |
| ingest | SUCCESS | 0.22 |
| clean | SUCCESS | 12.88 |
| model | SUCCESS | 5.3 |
