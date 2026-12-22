# Deployment Guide

The web application goes to Vercel, the API to Render, accounts and logs to managed PostgreSQL. Any host for containers with a persistent disk works for the API.

```
browser ── https ──► Vercel (static files)
                        │ /api/*  (rewrite, same origin for the browser)
                        ▼
                     Render: API container ──► persistent disk (DuckDB warehouse)
                        └────────────────────► managed PostgreSQL
```

The browser only talks to one origin. That is why the session cookie can be strict and no CORS settings are needed.

## Requirements

* API: 1 process, about 1.5 GB of memory while the pipeline runs, 2 GB disk. Free plans with 512 MB are too small.
* PostgreSQL 14 or newer
* HTTPS on both sides. With `ENVIRONMENT=production` the session cookie is sent over HTTPS only.

## 1. API on Render

1. Push the repository to GitHub.
2. In Render choose *New > Blueprint* and select the repository. `render.yaml` creates the database, the disk and the service.
3. Set `LLM_PROVIDER`, `LLM_MODEL` and `LLM_API_KEY` if you want the language model.
4. The server opens its port within seconds. Behind it, the migrations run, the application loads and, on the first
   start, the pipeline builds the warehouse in the background. Meanwhile `/health` answers 200 with
   `"status": "starting"` and other requests answer 503 with `Retry-After`. `https://<api>/health/ready` answers 200
   when everything is done. If the migrations or the start fail, the log says why and the service exits, so Render
   restarts it instead of serving errors (see `backend/app/asgi.py`).
5. If the warehouse is missing, `https://<api>/api/v1/health/ready` says why: `storage_writable`, `memory_limit_mb`
   against `pipeline_needs_mb`, and the status of the last pipeline run. On instances with less than 1.5 GB the pipeline
   is not started at all, because it would be killed for lack of memory on every start.
6. Open the service shell and create the first account:

   ```bash
   python -m app.cli create-user --email you@company.com --name "You" --role admin
   ```

   Create all further accounts on the Settings page. `seed-demo` refuses to run in production.

### Render Free (512 MB, no disk)

The full pipeline needs about 1.1 GB and the slow analyses up to 0.67 GB at their peak, so neither can run on a 512 MB
instance. The image therefore does both while it is **built** (Render builds have 8 GB): `python -m app.cli prebuild`
runs the unchanged pipeline and saves the results of the slow analyses next to the warehouse. Every start, including
each cold start after the free instance slept, finds the warehouse and those results in the image:

* no disk is needed, and none must be mounted at `/app/data` (it would hide the data in the image);
* the build's pipeline run (files, checksums, data-quality issues) is copied into PostgreSQL at the first start, once;
* the API stays below about 320 MB under load (measured with every endpoint, 512 MB limit, 0.1 CPU);
* analyses that are not saved are computed one at a time (`ANALYSIS_CONCURRENCY`, default 1);
* "Run pipeline" answers 503 `insufficient_resources` instead of starting a run that would end the process.
  To refresh the data, deploy again ("Manual Deploy > Clear build cache & deploy" downloads the dataset again).

Settings: `ENVIRONMENT=production`, `SECRET_KEY`, `DATABASE_URL` (Supabase session pooler), `FORWARDED_ALLOW_IPS=*`,
`ALLOW_REGISTRATION`. Leave `DATA_DIR` unset or set it to `/app/data`. The first start takes about two minutes on the free
CPU; `/health` answers within seconds, `/health/ready` once the data can be served.

To create the first administrator from the Render shell: `python -m app.cli create-user --email … --name … --role admin`.
The command loads only what it needs (about 60 MB), so it can run next to the API.

**Supabase instead of Render PostgreSQL:** remove the `databases` block and set `DATABASE_URL` to the *session pooler* connection string. `postgres://` and `postgresql://` addresses are both accepted.

## 2. Web application on Vercel

1. In [`frontend/vercel.json`](../frontend/vercel.json) replace `YOUR-API-HOST.onrender.com` with the API host and commit.
2. In Vercel import the repository with root directory `frontend`. The remaining settings come from the file.
3. Open the site and sign in.

Vercel ends rewritten requests after its proxy time limit. Slow first calculations are prepared in the background when the API starts, so sign in a minute after a deploy.

## 3. Scheduled reports

Run this every hour with the same environment and disk as the API, for example with cron on your own host:

```bash
python -m app.cli run-schedules
```

It writes due reports to `$DATA_DIR/reports`. A Render cron job cannot mount the disk of another service. On Render, call the command from the service shell or run API and cron on one machine.

## Environment variables

| Variable | Required | Meaning |
|---|---|---|
| `SECRET_KEY` | in production | Signs sessions, at least 32 characters. Changing it signs everyone out. |
| `DATABASE_URL` or `POSTGRES_*` | yes | Metadata database |
| `ENVIRONMENT` | yes, `production` | Secure cookies, strict start checks |
| `DATA_DIR` | yes | Folder on the persistent disk |
| `PORT` | set by the host | Port of the API |
| `FORWARDED_ALLOW_IPS` | behind a proxy | Whose forwarded headers to trust; `*` only if the API is reachable through the proxy alone |
| `RUN_PIPELINE_IF_EMPTY` | no, `true` | Load the data at the first start |
| `MIGRATION_TIMEOUT_SECONDS` | no, `180` | Give up on the migrations after this long and exit with an error |
| `PGCONNECT_TIMEOUT` | no, `15` | Seconds to wait for PostgreSQL to accept a connection |
| `PIPELINE_MIN_MEMORY_MB` | no, `1500` | Below this container memory the first-start pipeline is skipped with a clear message (it fails at 1.2 GB, succeeds at 1.5 GB). `0` turns the check off |
| `ANALYSIS_CONCURRENCY` | no, `1` | How many analyses that are not saved yet may be computed at the same time |
| `PREBUILD_DATA` (build argument) | no, `true` | `docker build --build-arg PREBUILD_DATA=false` skips building the data into the image (faster local builds) |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | no | Language model of the assistant |
| `CORS_ORIGINS` | no | Only if browsers call the API from another origin |
| `SESSION_HOURS`, `LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_MINUTES` | no | 8, 5, 15 |
| `SQL_TIMEOUT_SECONDS`, `SQL_MAX_ROWS` | no | 10, 1000 |
| `API_UPSTREAM` | web container only | Address of the API for nginx |

## Updates, backup, rollback

* **Update:** deploy the new version. Migrations run at start. If the warehouse structure changed, the API says so; start the pipeline on the monitoring page.
* **Backup:** PostgreSQL holds the only data that cannot be rebuilt (accounts, saved views, audit log). Use the provider's backups. The warehouse can be rebuilt any time.
* **Rollback:** redeploy the previous version. `alembic downgrade 0001` removes the Phase 3 tables including accounts.

## Checklist before publishing the repository

- [ ] `git status --ignored` lists `.env`, `data/`, `.venv/` and `node_modules/` as ignored
- [ ] No secrets in the history: `git log -p | grep -iE "api[_-]?key|password|secret"`, or a scanner such as gitleaks
- [ ] You are allowed to publish results based on the dataset. The raw files are not in the repository.
- [ ] A licence file is added. None is included, because the choice is yours.
- [ ] The host in `frontend/vercel.json` is right
- [ ] The CI workflow is green, and branch protection requires it
- [ ] Demo accounts do not exist on public deployments
