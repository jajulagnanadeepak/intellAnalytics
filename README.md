# Zippto Intelligence

Decision intelligence for Zippto's night delivery business: from a messy raw export of 340,249 order rows to a dashboard, a
statistically sound reading of a randomised experiment, and a one-page recommendation for the CFO.

![Executive overview](docs/screenshots/overview.png)

## What the data says

| Question | Answer |
|---|---|
| Do night orders make money? | No. They lose INR 21.52 each (a day order earns INR 97.17), INR 631,513 in eight weeks. |
| Why? | A night store gets 33 orders per night and needs 47 to cover its fixed cost. |
| Did free delivery work? | It raised orders per user by 14.9%, but cut margin per user by 31%. The lift fell from 37% in week 1 to about 0% in week 8. |
| Which city is worst? | Hyderabad (INR -52.14 per night order). Gurugram is too close to call. |
| What should the CFO do? | Charge the INR 25 fee, keep Bengaluru, review Mumbai monthly, reduce or pause night stores in Gurugram and Hyderabad. |

Details: [CFO memo (PDF)](docs/reports/cfo-memo.pdf), [all 12 business questions with SQL](docs/SQL_ANSWER_BOOK.md),
[unit economics](docs/UNIT_ECONOMICS.md), [experiment](docs/EXPERIMENT_ANALYSIS.md), [forecast](docs/FORECASTING.md),
[data quality](docs/DATA_QUALITY_REPORT.md).

## What you can do with it

| Page | Purpose |
|---|---|
| Executive Overview | 12 KPIs with their calculation, trends, city ranking, automated checks |
| Orders, Night vs Day, Unit Economics, City Performance | Filter by city, store, date, week, hour, period, experiment group and cohort. Drill from city to store, week to day, hour to single orders. Export CSV. |
| Experimentation Studio | Validity checks, effects with confidence intervals, weekly novelty analysis. Inconclusive results are labelled as such. |
| Customer Intelligence, Demand Forecasting | Repeat rate, cohorts, day-time behaviour; four-week forecast with model comparison |
| Scenario Simulator | Compare up to six scenarios, with break-even values |
| AI Data Assistant | Questions in plain language, answered with the calculation, the SQL and the sources |
| Reports and CFO Memo | Six reports as PDF and CSV, weekly schedules |
| Data Quality, SQL Explorer, Pipeline Monitoring | Ten documented cleaning issues, read-only SQL, run history, audit log |

| | |
|---|---|
| ![Unit economics](docs/screenshots/unit-economics.png) | ![Experiment](docs/screenshots/experiment.png) |
| ![Scenarios](docs/screenshots/scenarios.png) | ![Assistant](docs/screenshots/assistant.png) |

## Start it

**With Docker** (about 3 GB of free memory):

```bash
cp .env.example .env            # set POSTGRES_PASSWORD and SECRET_KEY
docker compose up -d --build    # the first start loads the data; this takes a few minutes
docker compose exec api python -m app.cli seed-demo   # prints one account per role and a generated password
```

Open <http://localhost:8080>. Until the data is loaded, pages say that the warehouse is not built yet.

**Without Docker** (Python 3.12+, Node 22+): see the [setup guide](docs/SETUP.md).

## Roles

| Role | Sees |
|---|---|
| CFO | Dashboard, margins, scenarios, experiment, forecast, reports, assistant |
| Growth Manager | Dashboard without cost and margin, experiment, customers, forecast, assistant |
| Operations Manager | Dashboard, margins and cost, forecast, scenarios, assistant |
| Data Analyst | Everything except account management |
| Administrator | Everything |

The server enforces this on every endpoint. Hidden fields are removed there, not in the browser. One deliberate exception: the
experiment page shows the Growth Manager the margin effect of the experiment, because the result cannot be judged without it.

## How it is built

React, TypeScript, Vite, Tailwind, Recharts, TanStack Query and Zustand in front of FastAPI. DuckDB holds the star schema built by dbt.
PostgreSQL holds accounts, audit log and pipeline history. See [architecture](docs/ARCHITECTURE.md), [API](docs/API.md),
[deployment](docs/DEPLOYMENT.md), [security](docs/SECURITY.md) and [metric definitions](docs/BUSINESS_METRIC_DEFINITIONS.md).

```
backend/    API, analytics, pipeline, tests
frontend/   web application, component and browser tests
dbt/        star schema and data tests
sql/        one query per business question
docs/       reports, guides, screenshots
data/       created by the pipeline, not in version control
```

## Tests

```bash
cd backend  && python -m pytest            # unit tests, and integration tests on the full dataset
cd frontend && npm test && npm run lint && npm run build
cd frontend && npm run e2e                 # needs a running backend, see docs/SETUP.md
```

## Limitations

* **Assistant.** Without a language model it answers a fixed set of questions and close variants, and declines the rest. The model path was
  tested with a simulated provider, not with a live one.
* **One dataset.** It covers 3 August to 22 November 2026. The pipeline reloads this file; it does not connect to live systems.
* **Experiment and forecast** always use the whole test period and do not follow the dashboard filters.
* **Scheduled reports** are written to a folder on the server by an hourly job you have to set up. They are not sent by email.
* **One API process.** Caches and the pipeline lock live in memory, so the API runs as a single worker.
* **No password reset by email.** An administrator resets passwords on the command line.
