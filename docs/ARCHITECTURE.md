# Architecture

Zippto Intelligence, Night Owl Delivery Analytics. The sections up to "Analytics layer" describe the data foundation:
acquire the dataset, ingest it with full lineage, clean it with an auditable rule per issue, model it
as a star schema, and serve data-quality results over an API.

## System diagram

```mermaid
flowchart LR
    subgraph Source
        Z[(Night Owl v1.1 zip<br/>CloudFront URL or local copy)]
    end
    subgraph Lake["data/ (file layers)"]
        R[raw/<br/>original zip + extracted files<br/>read-only]
        S[staging/<br/>parquet, all text + lineage cols]
        C[cleaned/<br/>typed parquet, one table per entity]
        Q[quarantine/<br/>test orders, duplicate rows]
        P[processed/<br/>warehouse.duckdb + dq_results.json]
    end
    subgraph Pipeline["backend/app/pipelines"]
        A[acquisition.py] --> I[ingestion.py<br/>contracts.py]
        I --> CL[cleaning.py<br/>10 audited issues]
        CL --> M[modeling.py<br/>dbt build]
    end
    subgraph Meta["PostgreSQL (metadata)"]
        PR[(pipeline_runs<br/>file_ingestions<br/>ingestion_errors<br/>dq_issues<br/>dq_metrics)]
    end
    subgraph API["FastAPI (backend/app/main.py)"]
        H[/health, /health/ready/]
        DQ[/api/v1/data-quality/*/]
        PL[/api/v1/pipeline/runs/]
    end
    Z --> A --> R
    I --> S
    CL --> C
    CL --> Q
    M --> P
    A & I & CL & M -. status, counts, errors .-> PR
    PR --> DQ & PL
    P --> DQ
    DBT[dbt/ project<br/>staging views + marts + tests] --> M
```

ASCII version (for terminals):

```
 zip ──► acquisition ──► data/raw (read-only)
                              │
                              ▼
                         ingestion  ──► data/staging/*.parquet   (+ file_ingestions, ingestion_errors)
                              │
                              ▼
                          cleaning  ──► data/cleaned/*.parquet    (+ dq_issues, dq_metrics)
                              │    └──► data/quarantine/*.parquet
                              ▼
                       dbt build (DuckDB) ──► data/processed/warehouse.duckdb  (analytics.* star schema)
                                                       │
 PostgreSQL metadata ◄──── pipeline_runs ──────────────┤
        │                                              │
        └──────────────► FastAPI /api/v1/... ◄─────────┘
```

## Components

| Layer | Technology | Code | Responsibility |
|---|---|---|---|
| Configuration | pydantic-settings | `app/core/config.py` | All settings from env / `.env`; business definitions (night window, launch time) in one place |
| Logging | stdlib logging, JSON formatter | `app/core/logging.py` | One JSON object per line with `extra` fields; request id on API logs |
| Errors | exception hierarchy + FastAPI handlers | `app/core/exceptions.py` | `ZipptoError` subclasses map to 404/422/503; unknown errors become a generic 500 |
| Connections | SQLAlchemy 2, DuckDB | `app/core/database.py` | Cached engine with `pool_pre_ping`, transactional `session_scope`, read-only DuckDB context |
| Metadata models | SQLAlchemy ORM + Alembic | `app/models/`, `alembic/` | Run history, file metadata, sampled row errors, issue audits, metric snapshots |
| Repositories | SQLAlchemy | `app/repositories/` | The only code that reads/writes metadata tables |
| Pipelines | pandas, NumPy, pyarrow | `app/pipelines/` | Acquisition, ingestion framework, cleaning rules, dbt stage, orchestrator |
| Analytical model | dbt Core + dbt-duckdb | `dbt/` | Staging views over cleaned parquet, star-schema marts, 70 data tests |
| Analytics queries | DuckDB | `app/analytics/warehouse.py` | Read-only queries used by the API |
| Services | plain Python | `app/services/` | Data-quality views, Markdown report generator |
| API | FastAPI + Pydantic | `app/api/`, `app/schemas/` | Health checks, data-quality dashboard, pipeline history/trigger |

## Architectural decisions (keep these in Phase 2)

1. **Two stores, two jobs.** PostgreSQL holds *application* data (runs, file metadata, quality results): small,
   transactional, many writers. DuckDB holds the *analytical* star schema: columnar, single file, fast scans of
   ~325k orders. The API reads both.
2. **Python cleans, dbt models.** Cleaning rules need row-level audit trails (counts before/after, quarantine
   files, evidence), which is simpler and testable in pandas. Dimensional modelling, keys and relationship tests are
   declarative SQL in dbt. dbt reads the cleaned parquet directly (`read_parquet`), so there is one source of truth.
3. **Layers are folders, writes are atomic.** raw → staging → cleaned/quarantine → processed. Every write goes to a
   temp file then `rename`, so re-running replaces outputs and never appends.
4. **Raw is immutable.** The zip is archived byte-for-byte; extracted files are `chmod 444`; a different file with
   the same name stops the pipeline instead of overwriting.
5. **Idempotency by checksum.** A file whose SHA-256 matches a previous successful ingestion (and whose staging
   parquet carries that checksum) is marked `SKIPPED`; `--force` re-ingests.
6. **Business definitions live in one place.** Night = IST hour in [0, 4); since launch = IST time ≥ 2026-09-28
   00:00. Python (`config.py`) and dbt (`dbt_project.yml` vars) carry the same values; a dbt test fails if
   `is_night` / `is_since_launch` ever disagree with the timestamp.
7. **Timestamps are stored twice, plus provenance.** `created_at_utc` and `created_at_ist` (both naive, zone given
   by the column name), `created_at_raw` and `source_timezone` on every row.
8. **Grain is explicit and enforced.** `fact_orders` is one row per order; refunds are pre-aggregated before the
   join; store-night costs have their own fact. dbt singular tests prove there is no fan-out.
9. **Nothing is deleted.** Rows that leave the cleaned set go to `data/quarantine/` with a reason.
10. **Docs come from runs.** `DATA_QUALITY_REPORT.md` is rendered from the metadata DB, so it cannot drift from the data.
11. **dbt runs in a child process.** DuckDB allows one read-write process per file; running dbt out of process
    releases the lock as soon as it finishes. Indexes are dropped on run start and re-created on run end because
    DuckDB cannot rename an indexed table, which is how dbt swaps tables.

## Analytics layer (Phase 2)

```
warehouse.duckdb ──► sql/business_questions/*.sql ─┐
                 ──► services/analytics/*          ├──► /api/v1/analytics/*  and  generated documents
cleaned/*.parquet, orders.csv ──► crosscheck.py ───┘        (pandas recalculation of all 12 answers)
```

| Service (`app/services/analytics/`) | Responsibility |
|---|---|
| `OrderAnalyticsService` | Runs the 12 SQL files, order KPIs |
| `UnitEconomicsService` | Contribution margin, store cost allocation, waterfall and heatmap data |
| `ExperimentAnalysisService` | Randomisation checks, treatment effects, novelty |
| `CustomerRetentionService` | Repeat rate, segments, cohorts, day-time comparison |
| `ForecastingService` | Models, time-based evaluation, forecast |
| `ScenarioSimulationService` | What-if projection and break-even |
| `BusinessInsightsService` | Answer table, findings, recommendations |

Decisions:

1. **SQL aggregates, Python does statistics.** The published SQL files are the ones the API executes.
2. **Store cost never comes from orders.** Totals read `fact_store_night_costs`, which has a row for every store-night. `fact_order_contribution` carries
   the order-level share for drill-downs only.
3. **Two routes to every answer.** `crosscheck.py` shares no code or table with the SQL. A mismatch is shown in the API and fails the tests.
4. **Cache by warehouse version.** Results stay in process memory, keyed by the warehouse file's time and size, so a pipeline run invalidates them. With several
   API workers each has its own cache. The first call for the experiment takes several seconds.
5. **Text follows numbers.** Interpretations and generated documents are assembled from results.

## Application layer (Phase 3)

```
browser: React (TanStack Query for data, Zustand for filters and theme)
   │  same origin, session cookie
   ▼
FastAPI  api/routes/{platform, workspace, analytics, data_quality, pipeline}
   │  deps.py: current_user, require(area)
   ├─► DashboardService            one aggregation for all cards, charts, tables and exports
   ├─► InsightDetectionService     seven rules and daily anomaly detection
   ├─► AssistantService            verified answers, or language model ─► sql_guard ─► number check
   ├─► ReportingService            one document model ─► screen, PDF, CSV
   ├─► AuthService, audit_service, schedule_service ─► PostgreSQL
   └─► sql_guard ─► DuckDB (read-only)
```

Decisions:

1. **One aggregation behind every number.** `DashboardService.aggregate` computes all metrics for any filter and split. Integration tests compare it with the 12 published
   SQL answers, which are a separate code path.
2. **Store cost follows the selection.** Filters that choose whole store-nights carry their full cost. Filters that cut through a night carry the orders' share. The answer says which applies.
3. **Access is decided on the server by area.** The browser only hides what the server would refuse.
4. **The assistant prefers tested code.** Known questions never reach a language model. Model answers are labelled, show their SQL, and lose their text if it contains a number that the result does not.
5. **The warehouse is replaced, not changed.** The pipeline builds a new file next to the live one and swaps it at the end. Readers never see a half-built state, and a failed build changes nothing.
6. **Only one run at a time.** A process lock and the run table prevent parallel runs. Runs whose process died are closed after an hour.
7. **One API process.** Caches and the lock are in memory. More processes would need Redis or similar.

## Tables for further work

* Business metrics: query `analytics.fact_orders` (filter `is_delivered`, `is_since_launch`, `is_night`),
  `analytics.fact_order_refunds` (attributed by `order_is_night`), `analytics.fact_store_night_costs`
  (includes zero-order nights), `analytics.fact_order_contribution`, and `analytics.fact_experiment_assignments`.
* Unit-economics inputs already on `fact_orders`: `net_revenue`, `rider_cost`, `packaging_cost`.
* Add new endpoints under `app/api/routes/` and new queries under `app/analytics/`; add dbt marts under `dbt/models/marts/`.
