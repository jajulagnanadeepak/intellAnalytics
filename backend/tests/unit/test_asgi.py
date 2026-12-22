"""The production entry point opens the port before the slow start-up work, and steps aside once it is done."""
from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import asgi
from app.asgi import StartupGate


def _wait(predicate, seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


def _inner() -> FastAPI:
    events: list[str] = []
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_):
        events.append("startup")
        yield
        events.append("shutdown")

    inner = FastAPI(lifespan=lifespan)
    inner.state.events = events

    @inner.get("/health")
    def health():
        return {"status": "ok", "environment": "production"}

    @inner.get("/api/v1/thing")
    def thing():
        return {"real": True}

    return inner


def test_port_answers_while_starting_then_hands_over() -> None:
    release = threading.Event()
    inner = _inner()
    order: list[str] = []

    def migrate():
        order.append("migrate")
        release.wait(10)

    def load():
        order.append("load")
        return inner

    gate = StartupGate(migrate=migrate, load=load, after_ready=lambda: order.append("pipeline"), on_failure=lambda code: order.append(f"exit {code}"))
    with TestClient(gate) as client:
        # The server is up while the migrations still run.
        r = client.get("/health")
        assert r.status_code == 200 and r.json()["status"] == "starting"
        r = client.get("/api/v1/thing")
        assert r.status_code == 503 and r.headers["retry-after"] == "30" and r.json()["error"]["code"] == "starting"
        assert client.get("/health/ready").status_code == 503  # not ready until the application answers
        release.set()
        _wait(lambda: gate.inner is not None and "pipeline" in order)
        assert client.get("/api/v1/thing").json() == {"real": True}
        assert client.get("/health").json()["status"] == "ok"
        assert inner.state.events == ["startup"]  # the application's own start-up ran
    assert order == ["migrate", "load", "pipeline"]  # the pipeline starts only after the API is ready
    assert inner.state.events == ["startup", "shutdown"]


@pytest.mark.parametrize("step", ["migrate", "load"])
def test_failed_start_is_reported_and_ends_the_process(step) -> None:
    exits: list[int] = []

    def boom():
        raise RuntimeError("database migrations failed with exit status 1")

    gate = StartupGate(migrate=boom if step == "migrate" else lambda: None, load=boom if step == "load" else _inner,
                       after_ready=lambda: pytest.fail("no pipeline after a failed start"), on_failure=exits.append)
    with TestClient(gate) as client:
        _wait(lambda: exits == [1])
        r = client.get("/health")
        assert r.status_code == 503 and r.json()["status"] == "failed"
        assert client.get("/api/v1/thing").json()["error"]["code"] == "start_failed"
        assert "RuntimeError" not in client.get("/api/v1/thing").text  # the cause is logged, not sent to the browser


def test_a_failing_pipeline_start_does_not_stop_the_api() -> None:
    def broken_pipeline():
        raise OSError("cannot fork")

    gate = StartupGate(migrate=lambda: None, load=_inner, after_ready=broken_pipeline, on_failure=lambda c: pytest.fail("must not exit"))
    with TestClient(gate) as client:
        _wait(lambda: gate.inner is not None)
        time.sleep(0.1)
        assert client.get("/api/v1/thing").status_code == 200


def test_migrations_have_a_time_limit(monkeypatch) -> None:
    def hang(*args, **kwargs):
        assert kwargs["timeout"] == 5 and kwargs["env"]["PGCONNECT_TIMEOUT"]
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(asgi.subprocess, "run", hang)
    with pytest.raises(RuntimeError, match="did not finish within 5 s"):
        asgi.run_migrations(timeout=5)


def test_failed_migrations_stop_the_start(monkeypatch) -> None:
    monkeypatch.setattr(asgi.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 1, "", "connection refused"))
    with pytest.raises(RuntimeError, match="exit status 1"):
        asgi.run_migrations(timeout=5)


def test_pipeline_starts_only_without_a_warehouse(monkeypatch, tmp_path) -> None:
    started: list[list[str]] = []

    class FakeProcess:
        def __init__(self, cmd, **kwargs):
            started.append(cmd)

        def wait(self):
            return 0

    monkeypatch.setattr(asgi.subprocess, "Popen", FakeProcess)
    warehouse = tmp_path / "warehouse.duckdb"
    monkeypatch.setattr(asgi, "warehouse_path", lambda: warehouse)
    monkeypatch.setattr(asgi, "pipeline_blocker", lambda: None)
    monkeypatch.setenv("RUN_PIPELINE_IF_EMPTY", "false")
    assert asgi.start_pipeline_if_needed() is None
    monkeypatch.setenv("RUN_PIPELINE_IF_EMPTY", "true")
    assert asgi.start_pipeline_if_needed() is not None
    assert started == [[sys.executable, "-m", "app.pipelines.run"]]
    warehouse.write_bytes(b"x")
    assert asgi.start_pipeline_if_needed() is None and len(started) == 1


def test_the_entry_point_imports_quickly() -> None:
    """Importing app.asgi must not pull in the analytics stack, or the port opens late again."""
    code = "import sys, app.asgi; heavy = [m for m in ('pandas', 'scipy', 'duckdb', 'statsmodels', 'app.main') if m in sys.modules]; print(heavy)"
    out = subprocess.run([sys.executable, "-c", code], cwd=asgi.BACKEND_DIR, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"


def test_real_application_runs_behind_the_gate(monkeypatch, tmp_path) -> None:
    """With the real application: no migrations here (tables are created directly), real routes after the hand-over."""
    from app.core.config import get_settings
    from app.core.database import Base, get_engine

    for k, v in {"DATABASE_URL": f"sqlite:///{tmp_path / 'meta.db'}", "DATA_DIR": str(tmp_path), "ENVIRONMENT": "test", "WARM_CACHE": "false", "LOG_JSON": "false"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        Base.metadata.create_all(get_engine())
        gate = StartupGate(migrate=lambda: None, load=asgi.load_application, after_ready=lambda: None, on_failure=lambda c: pytest.fail("start failed"))
        with TestClient(gate) as client:
            _wait(lambda: gate.inner is not None, 120)
            assert client.get("/health").json()["environment"] == "test"
            assert client.get("/api/v1/health/ready").json()["checks"]["database"] == {"ok": True}
            assert client.get("/api/v1/auth/config").status_code == 200
    finally:
        get_settings.cache_clear()
        get_engine.cache_clear()
