"""Production entry point: open the port at once, prepare the application behind it.

``uvicorn app.asgi:app`` binds its port only after it has imported the application. Importing ``app.main`` loads the
whole analytics stack (pandas, scipy, statsmodels, DuckDB): about half a minute on a fast machine and four minutes on
a small cloud instance, longer while the data pipeline competes for the same CPU. Hosts that wait for an open port
(Render: "Port scan timeout reached") give up first.

This module imports almost nothing. It opens the port, answers ``/health`` with ``"starting"`` and every other request
with 503 and ``Retry-After``, and meanwhile, in order:

1. runs the database migrations in a subprocess with a time limit,
2. imports the application and runs its startup (lifespan),
3. hands every request to the application,
4. starts the data pipeline in the background when there is no warehouse yet, at the lowest CPU priority and as the
   first process the kernel stops when memory runs out, so the pipeline can never take the API down with it.

If step 1 or 2 fails (database unreachable, wrong credentials, missing SECRET_KEY), the reason is logged and the
process exits with status 1, so the host shows the failure and restarts the service instead of serving errors.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable, MutableMapping
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

BACKEND_DIR = Path(__file__).resolve().parents[1]
LIVENESS = ("/health", "/api/v1/health")
APP_NAME = "Zippto Intelligence - Night Owl Delivery Analytics"

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
log = logging.getLogger("app.startup")


def _seconds(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# ---------------------------------------------------------------------- startup steps
def run_migrations(timeout: float | None = None) -> None:
    """``alembic upgrade head`` in its own process, so a database that never answers cannot hang the start."""
    timeout = timeout or _seconds("MIGRATION_TIMEOUT_SECONDS", 180)
    env = {**os.environ, "PGCONNECT_TIMEOUT": os.environ.get("PGCONNECT_TIMEOUT", "15")}  # libpq: give up on a silent server
    started = time.perf_counter()
    log.info("database migrations: starting (time limit %.0f s)", timeout)
    try:
        done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_DIR, env=env, timeout=timeout,
                              capture_output=True, text=True)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"database migrations did not finish within {timeout:.0f} s; check DATABASE_URL and that the database accepts connections") from exc
    for line in (done.stdout + done.stderr).splitlines():
        if line.strip():
            log.info("alembic: %s", line)
    if done.returncode != 0:
        raise RuntimeError(f"database migrations failed with exit status {done.returncode}; see the alembic lines above")
    log.info("database migrations: done in %.1f s", time.perf_counter() - started)


def import_build_metadata() -> None:
    """Record the image build's pipeline run in the real database (see app/services/build_import.py). Never fatal."""
    try:
        from app.core.config import get_settings
        from app.core.database import get_engine
        from app.services.build_import import import_build_run

        log.info("build metadata: %s", import_build_run(get_settings().data_dir, get_engine()))
    except Exception as exc:  # the API still serves analytics; only the pipeline history would be missing
        log.warning("build metadata: not imported (%s); the Data Quality and Pipeline pages may be empty", type(exc).__name__)


def prepare_database() -> None:
    run_migrations()
    import_build_metadata()


def load_application() -> ASGIApp:
    started = time.perf_counter()
    log.info("application: importing")
    from app.main import app as application

    log.info("application: imported in %.1f s", time.perf_counter() - started)
    return application


def warehouse_path() -> Path:
    from app.core.config import get_settings

    return get_settings().duckdb_path


def pipeline_blocker() -> str | None:
    """Why the first-start pipeline cannot succeed here, or None."""
    from app.core.config import get_settings
    from app.core.storage import memory_limit_mb, memory_problem, writable_problem

    settings = get_settings()
    return writable_problem(settings.data_dir) or memory_problem(memory_limit_mb(), settings.pipeline_min_memory_mb)


def _lowest_priority() -> None:  # pragma: no cover - runs in the child process on Linux
    os.nice(19)
    try:
        Path("/proc/self/oom_score_adj").write_text("1000")  # raising it needs no privileges
    except OSError:
        pass


def start_pipeline_if_needed() -> subprocess.Popen | None:
    """The start-up pipeline run, as start.sh did before, but only once the API is up."""
    if os.environ.get("RUN_PIPELINE_IF_EMPTY", "true").lower() != "true":
        return None
    path = warehouse_path()
    if path.exists():
        return None
    problem = pipeline_blocker()
    if problem:
        log.error("pipeline: not started: %s. The API runs, but data pages answer data_not_ready until a warehouse exists. "
                  "See /api/v1/health/ready and docs/DEPLOYMENT.md.", problem)
        return None
    log.info("pipeline: no warehouse at %s; building it in the background. Data pages answer data_not_ready until it is done.", path)
    proc = subprocess.Popen([sys.executable, "-m", "app.pipelines.run"], cwd=BACKEND_DIR, preexec_fn=_lowest_priority if os.name == "posix" else None)

    def reap() -> None:  # collect the exit status, so no zombie is left behind and the outcome is logged
        code = proc.wait()
        if code == 0:
            log.info("pipeline: finished")
        elif code in (-9, 137):
            log.error("pipeline: stopped by the system (exit %s), most likely out of memory. The first run needs about 1.5 GB.", code)
        else:
            log.error("pipeline: failed with exit status %s; see the pipeline page", code)

    threading.Thread(target=reap, name="pipeline-reaper", daemon=True).start()
    return proc


# ---------------------------------------------------------------------- the ASGI wrapper
def _json(status: int, body: dict, extra: list[tuple[bytes, bytes]] | None = None) -> tuple[dict, dict]:
    payload = json.dumps(body).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode()), (b"cache-control", b"no-store"),
               (b"x-content-type-options", b"nosniff"), *(extra or [])]
    return {"type": "http.response.start", "status": status, "headers": headers}, {"type": "http.response.body", "body": payload}


class StartupGate:
    """Answers at once while the application is prepared, then steps aside."""

    def __init__(self, migrate: Callable[[], None], load: Callable[[], ASGIApp], after_ready: Callable[[], object],
                 on_failure: Callable[[int], object] = os._exit) -> None:
        self.migrate, self.load, self.after_ready, self.on_failure = migrate, load, after_ready, on_failure
        self.inner: ASGIApp | None = None
        self.failed: str | None = None
        self.started = time.monotonic()
        self._stack = AsyncExitStack()
        self._task: asyncio.Task | None = None

    @property
    def state(self) -> str:
        return "ok" if self.inner else "failed" if self.failed else "starting"

    async def _prepare(self) -> None:
        try:
            await asyncio.to_thread(self.migrate)
            application = await asyncio.to_thread(self.load)
            lifespan = getattr(getattr(application, "router", None), "lifespan_context", None)
            if lifespan is not None:
                await self._stack.enter_async_context(lifespan(application))
            self.inner = application
            log.info("application: ready after %.1f s; serving requests", time.monotonic() - self.started)
        except Exception as exc:
            self.failed = f"{type(exc).__name__}: {exc}"
            log.critical("application: could not start: %s", self.failed, exc_info=exc)
            sys.stdout.flush()
            self.on_failure(1)
            return
        try:
            await asyncio.to_thread(self.after_ready)
        except Exception:  # the API keeps serving; the pipeline page shows what happened
            log.exception("pipeline: could not be started")

    async def _lifespan(self, receive: Receive, send: Send) -> None:
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                self._task = asyncio.create_task(self._prepare())
                await send({"type": "lifespan.startup.complete"})  # the server binds its port now
            elif message["type"] == "lifespan.shutdown":
                if self._task and not self._task.done():
                    self._task.cancel()
                await self._stack.aclose()
                await send({"type": "lifespan.shutdown.complete"})
                return

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
            return
        if self.inner is not None:
            await self.inner(scope, receive, send)
            return
        if scope["type"] != "http":  # websockets: refuse until ready
            await send({"type": "websocket.close", "code": 1013})
            return
        path = scope.get("path", "")
        if path in LIVENESS:
            # Alive and starting. Readiness (/health/ready) stays 503 until the application can answer.
            status = 503 if self.failed else 200
            start, body = _json(status, {"status": self.state, "app": APP_NAME, "environment": _environment(), "version": "starting",
                                         "seconds_since_start": round(time.monotonic() - self.started, 1)})
        else:
            message = "The service could not start." if self.failed else "The service is starting. Try again in a minute."
            start, body = _json(503, {"error": {"code": "starting" if not self.failed else "start_failed", "message": message, "details": {}}},
                                [(b"retry-after", b"30")])
        await send(start)
        await send(body)


def _environment() -> str:
    return os.environ.get("ENVIRONMENT", "development").strip().strip("\"'").strip().lower() or "development"


app = StartupGate(migrate=prepare_database, load=load_application, after_ready=start_pipeline_if_needed)
