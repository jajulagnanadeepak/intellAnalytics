# Setup Guide

For developers who want to run the application on their own machine without Docker.

## Requirements

* Python 3.12 or newer
* Node.js 22 or newer
* PostgreSQL 14 or newer. For a quick trial SQLite is enough: set `DATABASE_URL=sqlite:///./metadata.db`.
* About 2 GB of free memory while the pipeline runs

## 1. Backend

```bash
cp .env.example .env                       # set POSTGRES_PASSWORD (or DATABASE_URL) and SECRET_KEY
python -m venv .venv
source .venv/bin/activate                  # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cd backend
alembic upgrade head                       # create the metadata tables
python -m app.pipelines.run                # download, clean and model the data
python -m app.cli seed-demo                # one demo account per role; prints the generated password
uvicorn app.main:app --port 8000
```

If the dataset URL is blocked, put the zip in `data/raw/_archive/` or set `DATASET_ZIP_PATH`.

For your own account use `python -m app.cli create-user --email you@company.com --name "You" --role admin`. It asks for a password of at least 12 characters.

After the start the API calculates the slow analyses in the background. Pages that need them may take up to half a minute until that is done.

## 2. Web application

```bash
cd frontend
npm ci
npm run dev                                # http://localhost:5173, forwards /api to port 8000
```

Use `API_URL=http://127.0.0.1:9000 npm run dev` if the backend runs elsewhere.

## 3. Language model (optional)

| Setting | Gemini | OpenAI-compatible |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `openai` |
| `LLM_MODEL` | a model name from the provider | a model name from the provider |
| `LLM_API_KEY` | your key | your key (may be empty for local servers) |
| `LLM_BASE_URL` | leave empty | leave empty for OpenAI, otherwise for example `http://localhost:11434/v1` |

The provider receives the question, the table and column names, and up to 50 result rows without customer or order identifiers.

## 4. Tests

```bash
cd backend
python -m pytest tests/unit                # about a minute
python -m pytest tests/integration         # full dataset, a few minutes
ruff check app tests alembic

cd ../frontend
npm run lint && npm run typecheck && npm test && npm run build
```

Browser tests use a running backend with demo accounts:

```bash
export ZIPPTO_PASSWORD='the password used for seed-demo'
npx playwright install chromium            # or set PW_CHANNEL=chrome or msedge to use an installed browser
npm run build
API_URL=http://127.0.0.1:8000 npx playwright test --project=desktop --project=tablet --project=mobile
npx playwright test --project=screenshots  # refresh docs/screenshots
```

## 5. Refresh the documents

```bash
cd backend
python -m app.services.report_service            # data quality report
python -m app.services.analytics_report_service  # answer book, unit economics, experiment, forecast, CFO memo
```

## Problems

| Symptom | Cause and fix |
|---|---|
| "Analytical warehouse not built yet" | Run the pipeline |
| "The warehouse was built by an older pipeline version" | Run the pipeline again |
| Signed out after every restart | `SECRET_KEY` is empty, so a temporary key is used |
| "Pipeline run ... is still in progress" after a crash | Wait `PIPELINE_STALE_MINUTES` (60) or set it lower; the run is then closed as failed |
| Too many failed sign-ins | Wait 15 minutes, or `python -m app.cli reset-password --email ...` |
| Vitest cannot find its runner on Windows | Open the folder with a capital drive letter (`C:\...`) |
