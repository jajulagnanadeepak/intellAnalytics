# Authentication setup

How sign-in works in Zippto Intelligence, how to create the first accounts, and what was wrong with the
login on 22 December 2026.

## The login error of 22 December 2026

**Symptom.** Submitting the sign-in form at `http://localhost:5173` showed "Internal server error".
`POST /api/v1/auth/login` returned HTTP 500 and `GET /api/v1/health/ready` reported
`database: OperationalError`.

**Root cause.** There was no `.env` file. Without one, the API builds its metadata database URL from the
`POSTGRES_*` defaults: `postgresql+psycopg://zippto@localhost:5432/zippto`, with no password. A PostgreSQL
server from another project listens on port 5432 on this machine, and it refused the connection
(`fe_sendauth: no password supplied`). Every request that touches accounts failed, and the generic error
handler turned the database error into a 500. Even with a working connection, sign-in would still have
failed: the metadata database contained no accounts.

**Fix.**

| Change | File |
|---|---|
| A local `.env` (git-ignored) pointing `DATABASE_URL` at the already migrated SQLite metadata database `data/processed/metadata.db`, with a generated `SECRET_KEY` | `.env` |
| Database connection failures now return **503** `database_unavailable` with a plain message ("The service is temporarily unavailable…"), not a 500. The cause is logged on the server. | `backend/app/core/exceptions.py` |
| A development-only seed administrator, read from `DEV_ADMIN_EMAIL` / `DEV_ADMIN_PASSWORD` | `backend/app/services/auth_service.py`, `backend/app/main.py`, `backend/app/cli.py` |
| The sign-in pages show only messages meant for users; unexpected server errors become "Something went wrong on our side." | `frontend/src/pages/auth.tsx` |

**Evidence** (live API, after the fix): `/health/ready` → `ready`; wrong password → 401
"Email or password is incorrect."; admin sign-in → 200 with an HttpOnly cookie; `/dashboard/kpis` without a
cookie → 401; registration → 201; duplicate registration → 409; short password → 422; viewer opening unit
economics → 403; logout → 204 and `/auth/me` → 401 afterwards. The regression test
`test_database_outage_is_a_clear_503_not_a_500` covers the error mapping.

## How sign-in works

| Part | Implementation |
|---|---|
| Password storage | Argon2id hashes (`argon2-cffi`). Plain-text passwords are never stored or logged. |
| Password rule | At least 12 characters, checked on the server. The strength meter on the sign-up page is a guide only. |
| Session | A JWT signed with `SECRET_KEY` (HS256), sent in the `zippto_session` cookie: `HttpOnly`, `SameSite=Lax`, `Secure` in production. Lifetime: `SESSION_HOURS` (default 8). |
| Remember me | Ticked: the cookie lasts `SESSION_HOURS`. Not ticked: a browser-session cookie, removed when the browser closes. The token expires after `SESSION_HOURS` either way. |
| Cross-site requests | Changing requests made with the cookie must carry `X-Requested-With`, which browsers cannot add cross-site without CORS approval. |
| Ending sessions | Changing or resetting a password raises the user's `token_version`, which invalidates every token issued before. A deactivated account is refused on its next request. |
| Lockout | 5 wrong passwords lock the account for 15 minutes (`LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_MINUTES`). An unknown email gets the same answer and takes the same time as a wrong password. |
| Roles | Checked on the server for every endpoint (`require(...)` in `backend/app/api/deps.py`). The navigation only hides pages; the server is what refuses. |
| API clients | `POST /api/v1/auth/token` returns a bearer token for scripts. |

### Roles

| Role | Areas |
|---|---|
| Administrator | everything, including accounts |
| Data Analyst | overview, finance, experiment, customers, forecast, data (SQL, quality, pipeline), reports, assistant |
| CFO | overview, finance, experiment, forecast, reports, assistant |
| Growth Manager | overview, experiment, customers, forecast, assistant |
| Operations Manager | overview, finance, forecast, assistant |
| Viewer | overview only. Every self-registered account starts here. |

### Endpoints

| Method and path | Purpose | Session needed |
|---|---|---|
| `GET /api/v1/auth/config` | Whether sign-up is open, password minimum | no |
| `POST /api/v1/auth/register` | Create a viewer account and sign in (`email`, `full_name`, `password`, `accept_terms`) | no |
| `POST /api/v1/auth/login` | Sign in (`email`, `password`, `remember`) | no |
| `POST /api/v1/auth/logout` | Remove the session cookie | no |
| `GET /api/v1/auth/me` | The signed-in user and their areas | yes |
| `POST /api/v1/auth/password` | Change your password; ends your other sessions | yes |
| `GET/POST/PATCH /api/v1/users` | Manage accounts | administrator |

## Creating the first accounts

Choose one.

**1. Development seed administrator (automatic).** In `.env`:

```
ENVIRONMENT=development
DEV_ADMIN_EMAIL=admin@zippto.example
DEV_ADMIN_PASSWORD=<at least 12 characters>
```

When the API starts, it creates this administrator if, and only if, the environment is `development`
and the database has **no accounts at all**. It never changes an existing account. Run it by hand with
`python -m app.cli seed-admin`. The local `.env` on this machine already holds a generated password.
Read it from the file; it is not printed anywhere.

**2. One demo account per role** (development and tests):

```powershell
cd backend
$env:ZIPPTO_PASSWORD = "<a password of 12+ characters>"
python -m app.cli seed-demo
Remove-Item Env:ZIPPTO_PASSWORD
```

This creates or resets `cfo@`, `growth@`, `operations@`, `analyst@` and `admin@zippto.example`. Without
`ZIPPTO_PASSWORD` it generates a password and prints it once. It refuses to run in production.

**3. A named account (any environment):**

```powershell
python -m app.cli create-user --email ada@company.com --name "Ada Byron" --role data_analyst
```

The command asks for the password without showing it.

## Self-service sign-up

`ALLOW_REGISTRATION` controls `/register`. If it is unset, sign-up is open in development and test and closed
in production. New accounts always get the **viewer** role; the request cannot choose a role. An
administrator can then grant a role under **Settings → Accounts**. When sign-up is closed, the page says so,
and the API answers 403.

## Password reset

There is no email service, so there are no reset links or email verification. These buttons are not shown,
so nothing looks like it works when it does not. "Forgot password?" explains the process:

1. The user asks an administrator.
2. The administrator runs `python -m app.cli reset-password --email user@company.com`. This sets a temporary
   password and ends all of that user's sessions.
3. The user signs in and picks a new password under **Settings → Change password**.

Email reset and verification need an outgoing mail service (SMTP or an API) and a signed one-time-token
table. Both are listed as remaining work in `FINAL_UI_UX_AUDIT.md`.

## Known limits

- **Sign out** removes the cookie from the browser. Because tokens are stateless, a copy of the token taken
  before sign-out would stay valid until it expires. To end every session at once, change the password.
- **Registration has no rate limit or CAPTCHA.** Before opening sign-up on a public deployment, put a rate
  limit in front of `/api/v1/auth/register`, or set `ALLOW_REGISTRATION=false`.
- **Single sign-on** (Google, Microsoft) is not configured, so no such buttons are shown.

## Production checklist

- `ENVIRONMENT=production` turns on `Secure` cookies and refuses to start without a `SECRET_KEY` of 32 or more
  characters.
- Leave `DEV_ADMIN_*` unset. They are ignored outside development anyway.
- Decide on `ALLOW_REGISTRATION` explicitly.
- Serve the web application and the API from one origin (nginx, Vercel rewrites), or list the web origin in
  `CORS_ORIGINS`.
