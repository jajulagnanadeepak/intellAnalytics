# Local setup guide (Windows, PowerShell)

For running Zippto Intelligence on this Windows machine without Docker. `SETUP.md` covers macOS, Linux and
Docker Compose.

| | |
|---|---|
| Web application | http://localhost:5173 |
| API | http://127.0.0.1:8000/api/v1 |
| API reference (Swagger) | http://127.0.0.1:8000/api/docs, also at http://localhost:5173/api/docs |
| Readiness check | http://127.0.0.1:8000/api/v1/health/ready |

## What the project uses

| Part | Tool | Declared in |
|---|---|---|
| Backend | Python 3.12+ (the `backend\.venv` here is 3.14), FastAPI, Uvicorn, SQLAlchemy, Alembic | `backend\pyproject.toml`, `backend\requirements.txt` (the same packages plus the test tools) |
| Metadata database | SQLite file `data\processed\metadata.db` locally, PostgreSQL in Docker or production | `DATABASE_URL` in `.env` |
| Analytical warehouse | DuckDB file `data\processed\warehouse.duckdb`, built by the pipeline with dbt | |
| Frontend | Node 22+ (here 26), npm, Vite, React 19, TypeScript, Tailwind CSS 4 | `frontend\package.json`, `package-lock.json` |

## 1. Dependencies

The original "No module named uvicorn" error meant the packages were not yet installed in `backend\.venv`.
Install them from the project's own requirements file:

```powershell
cd C:\Users\91756\Desktop\zippto-intelligence\backend
.\.venv\Scripts\Activate.ps1
python --version                       # 3.12 or newer
python -m pip install -r requirements.txt
python -c "import fastapi, uvicorn, sqlalchemy, alembic, duckdb, psycopg, jwt, argon2; print('imports ok')"
```

```powershell
cd C:\Users\91756\Desktop\zippto-intelligence\frontend
npm ci
```

## 2. Environment (`.env` in the repository root)

A working `.env` already exists on this machine. It is git-ignored; never commit it. To make one elsewhere,
copy `.env.example` and set:

| Variable | Needed | Value used here |
|---|---|---|
| `ENVIRONMENT` | yes | `development` |
| `SECRET_KEY` | yes in production; strongly advised locally, or sessions end on every restart | generated: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `DATABASE_URL` | yes, unless you use the `POSTGRES_*` parts | `sqlite:///C:/Users/91756/Desktop/zippto-intelligence/data/processed/metadata.db` |
| `DEV_ADMIN_EMAIL`, `DEV_ADMIN_PASSWORD` | optional; creates the first administrator in development | `admin@zippto.example` and a generated password (read it from `.env`) |
| `ALLOW_REGISTRATION` | optional | `true` |
| `CORS_ORIGINS` | no; Vite forwards `/api`, so the browser sees one origin | empty |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` | optional | `none`: the assistant answers its verified questions and declines the rest |

To connect the AI assistant to Gemini, set `LLM_PROVIDER=gemini`, `LLM_MODEL=<a Gemini model name>` and
`LLM_API_KEY=<your key>`. No key is configured on this machine.

> Do not point `DATABASE_URL` at `localhost:5432` unless that server is meant for this project. The
> PostgreSQL server on port 5432 here belongs to something else. Without `.env`, the API tried that server
> and every sign-in failed with "Internal server error". See `AUTHENTICATION_SETUP.md`.

## 3. Database

SQLite needs no service. The schema is already at the latest migration (`0002`). After pulling new code,
or with a new database file:

```powershell
cd C:\Users\91756\Desktop\zippto-intelligence\backend
alembic upgrade head
```

The cleaned data and warehouse already exist (`data\cleaned`, `data\processed\warehouse.duckdb`, 325,642
rows in `analytics.fact_orders`). To rebuild them from the raw export (about 2.5 minutes):

```powershell
python -m app.pipelines.run
```

**Using PostgreSQL instead.** Start the project's own database with Docker
(`docker compose up -d db`, after setting `POSTGRES_PASSWORD` in `.env`), then set
`DATABASE_URL=postgresql+psycopg://zippto:<password>@localhost:5432/zippto`, or set `DB_PORT` to another
port if 5432 is taken, and run `alembic upgrade head`.

## 4. Accounts

The administrator from `DEV_ADMIN_EMAIL` is created when the API first starts with an empty account table.
For one demo account per role (needed by the browser tests):

```powershell
$env:ZIPPTO_PASSWORD = "<12+ characters>"
python -m app.cli seed-demo
Remove-Item Env:ZIPPTO_PASSWORD
```

Anyone can also create a viewer account at http://localhost:5173/register. More in `AUTHENTICATION_SETUP.md`.

## 5. Start the backend

```powershell
cd C:\Users\91756\Desktop\zippto-intelligence\backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000
```

Check it: http://127.0.0.1:8000/api/v1/health/ready should answer
`{"status":"ready","checks":{"database":{"ok":true},"warehouse":{"ok":true,...}}}`.

## 6. Start the frontend

In a second terminal:

```powershell
cd C:\Users\91756\Desktop\zippto-intelligence\frontend
npm run dev
```

Open http://localhost:5173. If the API runs on another port: `$env:API_URL = "http://127.0.0.1:9000"; npm run dev`.

## 7. Checks and tests

```powershell
# Backend
cd C:\Users\91756\Desktop\zippto-intelligence\backend
python -m ruff check app tests alembic
python -m pytest tests -q                      # unit and full-dataset integration, about 8 minutes

# Frontend
cd C:\Users\91756\Desktop\zippto-intelligence\frontend
npm run lint
npm run typecheck
npm test                                       # run from a path with a capital C:\ drive letter
npm run build

# Browser tests: API running, demo accounts seeded, Microsoft Edge installed
$env:ZIPPTO_PASSWORD = "<the demo password>"
$env:PW_CHANNEL = "msedge"
npx playwright test --project=setup --project=desktop --project=tablet --project=mobile
```

## Test results, 22 December 2026

See the table in `FINAL_UI_UX_AUDIT.md`, section "Test evidence".

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `No module named uvicorn` | Packages not installed in the active environment: `python -m pip install -r requirements.txt` with `backend\.venv` active. |
| Sign-in says "The service is temporarily unavailable" | The metadata database cannot be reached. Check `DATABASE_URL` and `/api/v1/health/ready`. |
| "Email or password is incorrect" for every account | No accounts yet: set `DEV_ADMIN_*` and restart the API, or run `python -m app.cli seed-admin`. |
| Sessions end whenever the API restarts | `SECRET_KEY` is empty, so a temporary key is used. Set one in `.env`. |
| Port 8000 already in use | Another API is running. Start this one with `--port 8001` and the frontend with `$env:API_URL = "http://127.0.0.1:8001"`. |
| Pages say "Still calculating" | The first statistical analyses after a start take up to half a minute. |
