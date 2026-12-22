# Data Model

The analytical model is a star schema in DuckDB (`data/processed/warehouse.duckdb`, schema `analytics`), built by
dbt from the cleaned parquet files. Staging views live in schema `staging`. Row counts are from the Night Owl v1.1 run.

## Entity-relationship diagram

```mermaid
erDiagram
    dim_city ||--o{ dim_stores : "city_id"
    dim_city ||--o{ dim_riders : "city_id"
    dim_city ||--o{ dim_customers : "city_id"
    dim_city ||--o{ fact_orders : "city_id"
    dim_customers ||--o{ fact_orders : "customer_id"
    dim_stores ||--o{ fact_orders : "store_id"
    dim_riders ||--o{ fact_orders : "rider_id"
    dim_date ||--o{ fact_orders : "date_key"
    dim_time ||--o{ fact_orders : "time_key"
    fact_orders ||--o| fact_order_refunds : "order_id (0 or 1 refund)"
    dim_customers ||--|| fact_experiment_assignments : "customer_id"
    dim_stores ||--o{ fact_store_night_costs : "store_id (night_enabled only)"
    dim_date ||--o{ fact_store_night_costs : "night_date_key"
    dim_date ||--o{ fact_order_refunds : "refund_date_key / order_date_key"
```

## Tables

| Table | Grain | Rows | Primary key | Notes |
|---|---|---|---|---|
| `fact_orders` | one cleaned order | 325,642 | `order_id` | DELIVERED + CANCELLED; refunds pre-aggregated (`refund_amount`, `refund_count`) |
| `fact_order_refunds` | one refund event | 10,005 | `refund_id` | `order_id` → parent; carries parent's `order_is_night`, `order_is_since_launch`, `order_date_key` |
| `fact_experiment_assignments` | one assigned customer | 42,000 | `customer_id` | 21,098 free_delivery, 20,902 control; all assigned 2026-09-28 |
| `fact_store_night_costs` | night-enabled store × night since launch | 896 | (`store_id`, `night_date_key`) | 16 stores × 56 nights (2026-09-28 to 2026-11-22), zero-order nights included |
| `dim_customers` | customer | 42,000 | `customer_id` | city, signup date, experiment group (1:1) |
| `dim_stores` | dark store | 28 | `store_id` | 7 per city, 4 per city night-enabled |
| `dim_riders` | rider | 240 | `rider_id` | 60 per city |
| `dim_city` | canonical city | 4 | `city_id` (BEN, MUM, GUR, HYD) | `raw_spellings` lists every spelling seen |
| `dim_date` | IST calendar day | 113 | `date_key` (YYYYMMDD) | 2026-08-03 → 2026-11-23 (last day only holds refunds); `study_week` 1-16, `is_since_launch`, `is_in_order_window` |
| `dim_time` | IST minute of day | 1,440 | `time_key` (HHMM) | `is_night`, `day_part`, `rider_cost_per_order` for that hour |

## Preventing double counting

* **Refunds** are one-to-many in principle. `fact_orders` joins a *pre-aggregated* refund CTE (one row per
  `order_id`), so the join cannot multiply orders. Test `assert_refunds_not_double_counted` checks that the refund
  total on `fact_orders` equals the total in `fact_order_refunds`; `assert_fact_orders_matches_cleaned` checks
  that `fact_orders` has exactly as many rows as the cleaned orders.
* **Night store cost** is a fixed cost per store-night, not per order. It lives in `fact_store_night_costs`, never
  on `fact_orders`, so summing order rows can never repeat it. `night_store_cost_per_delivered_order` is
  provided for allocation; zero-order nights keep their cost with a NULL per-order value.
  `assert_store_nights_complete` checks that every night-enabled store has every night.
* **Experiment group** is one row per customer. Join it to orders by `customer_id` (many orders → one group),
  never the reverse.
* **Rider cost** is a per-order rate looked up by IST hour (`dim_time`), so it is safe to sum over orders.

## Analytics marts added in Phase 2

| Table | Grain | Rows | Notes |
|---|---|---|---|
| `fact_order_contribution` | one delivered order | 316,981 | every margin component; `night_store_cost_allocated` is the order's share of its store-night. Do not use it for totals: a store-night without orders has no row here |
| `mart_order_360` | one delivered order | 316,981 | all filter attributes and margin components in one table; source of the dashboard |
| `fact_raw_order_rows` | one line of raw `orders.csv` | 340,249 | audit table for question 11 |
| `fact_duplicate_rows_removed` | one quarantined duplicate row | 3,685 | audit table for question 10 |

## Relationships enforced by dbt tests

`fact_orders.customer_id → dim_customers`, `.store_id → dim_stores`, `.rider_id → dim_riders`,
`.city_id → dim_city`, `.date_key → dim_date`, `.time_key → dim_time`; `fact_order_refunds.order_id → fact_orders`;
`fact_experiment_assignments.customer_id → dim_customers`; `fact_store_night_costs.store_id → dim_stores`;
`dim_stores/dim_riders.city_id → dim_city`. Plus `unique`/`not_null` on every key, accepted values on status,
`source_timezone`, `experiment_group` and city names, and singular tests in `dbt/tests/`
(night flag vs IST hour, no pre-launch night orders, refund ≤ order GMV, completeness of store-nights).

## Indexes

DuckDB ART indexes, created by the `on-run-end` hook (`dbt/macros/indexes.sql`):

| Index | Table | Columns |
|---|---|---|
| `ix_fact_orders_date` | fact_orders | date_key |
| `ix_fact_orders_store` | fact_orders | store_id |
| `ix_fact_orders_customer` | fact_orders | customer_id |
| `ix_fact_orders_city_night` | fact_orders | city_id, is_night, is_since_launch |
| `ix_fact_refunds_order` | fact_order_refunds | order_id |
| `ix_fsnc_store_date` | fact_store_night_costs | store_id, night_date_key |
| `ix_dim_customers_city` | dim_customers | city_id |
| `ix_dim_stores_city` | dim_stores | city_id |

DuckDB answers most analytical scans from columnar zone maps; the indexes mainly speed up point lookups and joins
on keys. PostgreSQL metadata tables have their own indexes (see the Alembic migration):
`ix_pipeline_runs_status_started`, `ix_file_ingestions_sha_status`, `ix_file_ingestions_dataset`,
unique `ix_dq_issues_run_key`, unique `ix_dq_metrics_run_name`.

## Metadata schema (PostgreSQL)

| Table | Grain | Key columns |
|---|---|---|
| `pipeline_runs` | one pipeline execution | `run_uuid`, `status`, `stages` (JSON per stage: status, seconds, counts), `data_quality_score`, `error_message` |
| `file_ingestions` | one source file in one run | `dataset`, `sha256`, `status`, `row_count`, `batch_count`, `error_count`, `discovered_schema`, `schema_drift`, `staging_path` |
| `ingestion_errors` | one sampled invalid value | `file_ingestion_id`, `source_row_number`, `column_name`, `error_type`, `raw_value` |
| `dq_issues` | one investigated issue in one run | the 7 documented fields per issue + `details` JSON |
| `dq_metrics` | one named metric payload per run | `metric_name` (e.g. `timezone`, `city_normalization`, `quality_score`), `payload` JSON |
