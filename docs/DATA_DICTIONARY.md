# Data Dictionary

Source: Night Owl v1.1 (`zippto_night_owl_v1.1.zip`, SHA-256 `51695f15…946e`). Every source file was profiled
before any rule was written; observed values below come from that profiling and from the pipeline's stored schema
discovery (`GET /api/v1/data-quality/inventory`).

## 1. Source files (raw layer)

| File | Rows | Grain | Notes |
|---|---|---|---|
| `orders.csv` | 340,249 | one order *event row* (may repeat, may be a refund) | 15 columns, all read as text |
| `customers.csv` | 42,000 | customer | ids `C000000`–`C041999`, signup 2025-06-30 → 2026-08-03 |
| `stores.csv` | 28 | dark store | 7 per city; 16 night-enabled (`S???00`–`03`) |
| `riders.csv` | 240 | rider | 60 per city |
| `experiment_assignment.csv` | 42,000 | customer | `free_delivery` 21,098 / `control` 20,902; all `assigned_at` 2026-09-28 |
| `cost_rider_by_hour.csv` | 24 | IST hour | rider cost per order: 58 (00-03), 42 (04-05, 22-23), 34 (06-21) |
| `cost_sheet.json` | 1 object | constants | margin 0.22, packaging 7.0, night store cost 2,300 INR per store-night |
| `questions.md`, `README.md` | – | documents | business questions and definitions; preserved in raw, not ingested |

### orders.csv

| Column | Raw type | Contract | Observed |
|---|---|---|---|
| `order_id` | text | `^[OT]\d{7}(-R)?$` | 336,547 distinct over 340,249 rows; `-R` suffix on refund rows; `T` prefix on test orders |
| `customer_id` | text | `^C(\d{6}\|_TEST_QA)$` | 40,403 distinct; `C_TEST_QA` on the 917 test rows |
| `store_id` | text | `^S[A-Z]{3}\d{2}$` | 28 values, all in stores.csv |
| `rider_id` | text | `^R[A-Z]{3}\d{3}$` | 240 values, all in riders.csv, always in the store's city |
| `city` | text | free text | 13 spellings of 4 cities (see report) |
| `created_at` | text | timestamp | `YYYY-MM-DD HH:MM:SS` on all 238,025 `app` rows (IST); `YYYY-MM-DDTHH:MM:SSZ` on all 102,224 `legacy_pos` rows (UTC) |
| `source_system` | text | enum | `app`, `legacy_pos` |
| `status` | text | enum | `DELIVERED` 321,328, `REFUNDED` 10,128, `CANCELLED` 8,793 |
| `gmv` | text→float | > 0 on orders, < 0 on refunds | −3,166.67 … 4,088.40; refund rows negative; test rows exactly 1.00 |
| `discount` | text→float | 0 ≤ discount ≤ gmv | 0 … 75.00; 171 rows exceed gmv (all test orders) |
| `delivery_fee` | text→float | {0, 15, 25} | 15 day; 25 night control; 0 night free-delivery group and refunds |
| `promo_code` | text, nullable | – | empty 280,899; `SAVE15` 53,726 (day); `NIGHT15` 5,624 (night) |
| `promised_minutes` | text→int | {10, 15} | 10 for day orders, 15 for night orders |
| `delivered_minutes` | text→int, nullable | 1–120 | written as floats (`9.0`); 4–27 on DELIVERED; empty on CANCELLED/REFUNDED |
| `is_test` | text→bool | – | `True` on 917 rows |

## 2. Cleaned layer (`data/cleaned/*.parquet`)

### orders.parquet (325,642 rows, one per `order_id`)

| Column | Type | Meaning |
|---|---|---|
| `order_id`, `customer_id`, `store_id`, `rider_id` | string | keys (test orders removed) |
| `city` | string | canonical city: Bengaluru, Mumbai, Gurugram, Hyderabad |
| `city_raw` | string | city text exactly as received |
| `status` | string | DELIVERED or CANCELLED (refund rows moved out) |
| `is_delivered` | bool | status = DELIVERED |
| `created_at_raw` | string | timestamp text exactly as received |
| `source_system` | string | app / legacy_pos |
| `source_timezone` | string | `IST` or `UTC`: zone the raw text was in |
| `timezone_corrected` | bool | raw text was UTC and was converted |
| `created_at_utc` | timestamp (naive, UTC) | instant in UTC |
| `created_at_ist` | timestamp (naive, IST) | instant in Asia/Kolkata (UTC+05:30) |
| `order_date_ist`, `order_hour_ist` | date-time, int | IST calendar day and hour |
| `is_night` | bool | IST hour in [0, 4) |
| `is_since_launch` | bool | `created_at_ist` ≥ 2026-09-28 00:00 |
| `gmv`, `discount`, `delivery_fee` | float | INR |
| `promo_code` | string, nullable | NULL = no promo |
| `has_promo` | bool | promo_code is not NULL |
| `promised_minutes`, `delivered_minutes` | Int64 | minutes; delivered NULL when not delivered |
| `on_time` | boolean, nullable | delivered_minutes ≤ promised_minutes; NULL when not delivered |
| `refund_amount`, `is_refunded` | float, bool | sum of refunds for this order (0 if none) |
| `_source_file`, `_source_row_number`, `_run_id`, `_ingested_at` | lineage | where the surviving row came from |

### order_refunds.parquet (10,005 rows)

`refund_id` (original `…-R` id), `order_id` (parent), `customer_id`, `store_id`, `rider_id`, `city`,
`created_at_raw`, `source_system`, `source_timezone`, `created_at_utc`, `created_at_ist` (refund time),
`parent_created_at_ist`, `refund_lag_hours` (always 6.0 in this dataset), `refund_amount` (positive INR = −gmv), lineage.

### Dimensions and reference

* `customers.parquet`: `customer_id`, `city`, `signup_date` (datetime)
* `stores.parquet`: `store_id`, `city`, `night_enabled` (bool)
* `riders.parquet`: `rider_id`, `city`
* `experiment_assignments.parquet`: `customer_id`, `experiment_group`, `assigned_at`
* `rider_cost_by_hour.parquet`: `hour` (0-23), `rider_cost_per_order`
* `cost_sheet.parquet`: `gross_margin_on_goods`, `packaging_cost_per_order`, `night_store_cost_per_store_per_night_inr`, `notes`

### Quarantine (`data/quarantine/`)

* `orders_test_orders.parquet`: 917 test rows, `quarantine_reason = test_order`
* `orders_duplicates.parquet`: 3,685 removed copies, `quarantine_reason = duplicate_order_id`

## 3. Star schema (`analytics.*` in DuckDB)

### fact_orders

`order_id` PK · `customer_id`, `store_id`, `rider_id`, `city_id` FKs · `date_key` (YYYYMMDD, IST) · `time_key`
(HHMM, IST) · `created_at_utc`, `created_at_ist`, `created_at_raw`, `source_system`, `source_timezone`,
`timezone_corrected` · `status`, `is_delivered`, `is_night`, `is_since_launch` · `gmv`, `discount`,
`delivery_fee`, `promo_code`, `has_promo` · `promised_minutes`, `delivered_minutes`, `on_time` ·
`refund_amount`, `refund_count`, `net_gmv` (= gmv − refund_amount) ·
`net_revenue` (= 0.22 × (gmv − discount) + delivery_fee, per cost_sheet) · `rider_cost` (hourly rate for the IST
order hour) · `packaging_cost` (7.0) · `city_raw`, `source_row_number`, `run_id`.

The three cost columns are inputs for Phase 2; which orders they apply to (for example delivered only) is a
Phase 2 decision and is not baked in.

### fact_order_refunds

`refund_id` PK · `order_id` FK → fact_orders · `customer_id`, `store_id`, `rider_id`, `city_id` ·
`refund_date_key`, `order_date_key` · `refunded_at_utc`, `refunded_at_ist`, `created_at_raw`, `source_system`,
`source_timezone` · `refund_amount`, `order_gmv`, `refund_share_of_gmv` (0.2–1.0) · `order_is_night`,
`order_is_since_launch` (use these to attribute refunds) · `refund_lag_hours`.

### fact_experiment_assignments

`customer_id` PK/FK · `experiment_group` (`free_delivery` | `control`) · `assigned_date`, `assigned_date_key` · `city_id`.

### fact_store_night_costs

(`store_id`, `night_date_key`) PK · `city_id` · `night_date` · `night_store_cost` (2,300) · `night_orders`,
`delivered_night_orders` · `is_zero_order_night` · `night_store_cost_per_delivered_order` (NULL on zero-order nights).

### Dimensions

* `dim_city`: `city_id`, `city_name`, `raw_spellings` (list)
* `dim_customers`: `customer_id`, `city_id`, `city_name`, `signup_date`, `experiment_group`
* `dim_stores`: `store_id`, `city_id`, `city_name`, `night_enabled`
* `dim_riders`: `rider_id`, `city_id`, `city_name`
* `dim_date`: `date_key`, `date_day`, `day_of_week` (0 = Sunday), `day_name`, `is_weekend`, `iso_week`,
  `study_week` (1 = week of 2026-08-03), `week_start`, `is_since_launch`, `is_in_order_window`
* `dim_time`: `time_key`, `hour_ist`, `minute_ist`, `is_night`, `day_part`, `rider_cost_per_order`

## 4. Observed facts worth knowing

* Night orders (00-04 IST) exist only since launch: 30,596 order rows, all from night-enabled stores, all with
  `promised_minutes = 15`. Before launch there are none, which is a useful timezone sanity check.
* At night, the free-delivery group pays 0 delivery fee and the control group pays 25; by day everyone pays 15.
* Refund rows are stamped exactly 6 hours after their order; attributing refunds by refund time would move some
  night refunds into the day, so the model attributes them by the parent order.
* 1,598 customers in `customers.csv` placed no order in the 16 weeks; they still count as assigned users in the experiment.
