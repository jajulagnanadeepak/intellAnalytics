"""Why a warehouse is missing, said plainly: storage, memory and the last pipeline run.

Production answered {"warehouse": {"ok": false, "error": "IOException"}} with no way to tell a missing file from a
locked one, or a full disk from a pipeline killed for lack of memory. These tests pin down the explanation readiness
now gives, and that the first-start pipeline is not launched where it cannot succeed.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime

import duckdb
import pytest
from fastapi.testclient import TestClient

from app import asgi
from app.core.config import get_settings
from app.core.database import Base, get_engine, session_scope
from app.core.storage import memory_limit_mb, memory_problem, writable_problem
from app.models import PipelineRun


# ---------------------------------------------------------------------- container facts
@pytest.mark.parametrize("content,expected", [("536870912\n", 512), ("2147483648", 2048), ("max\n", None), (str(1 << 62), None), ("garbage", None)])
def test_memory_limit_is_read_from_cgroups(tmp_path, content, expected) -> None:
    f = tmp_path / "memory.max"
    f.write_text(content)
    assert memory_limit_mb((f,)) == expected


def test_memory_limit_unknown_outside_a_container(tmp_path) -> None:
    assert memory_limit_mb((tmp_path / "absent", tmp_path / "also-absent")) is None


def test_memory_problem() -> None:
    assert "512 MB is below the 1500 MB" in memory_problem(512, 1500)
    assert memory_problem(2048, 1500) is None
    assert memory_problem(None, 1500) is None  # unknown limit: do not guess
    assert memory_problem(512, 0) is None  # check turned off


def test_writable_data_dir(tmp_path) -> None:
    assert writable_problem(tmp_path / "data") is None
    assert (tmp_path / "data" / "processed").is_dir()  # created, as the pipeline needs it
    assert list((tmp_path / "data" / "processed").iterdir()) == []  # the probe file is removed


@pytest.mark.skipif(os.name != "posix" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs POSIX permissions and a non-root user")
def test_read_only_data_dir_is_reported(tmp_path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        assert "not writable" in writable_problem(locked)
    finally:
        locked.chmod(0o700)


def test_a_file_in_place_of_data_dir_is_reported(tmp_path) -> None:
    blocker = tmp_path / "data"
    blocker.write_text("not a folder")
    assert writable_problem(blocker) is not None


# ---------------------------------------------------------------------- readiness explains a missing warehouse
@pytest.fixture
def ready_client(tmp_path, monkeypatch):
    for k, v in {"DATA_DIR": str(tmp_path / "data"), "DATABASE_URL": f"sqlite:///{tmp_path / 'meta.db'}", "ENVIRONMENT": "test", "WARM_CACHE": "false",
                 "LOG_JSON": "false", "PIPELINE_MIN_MEMORY_MB": "1500"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    get_engine.cache_clear()
    Base.metadata.create_all(get_engine())
    from app.main import create_app
    yield TestClient(create_app())
    get_settings.cache_clear()
    get_engine.cache_clear()


def test_missing_warehouse_is_explained(ready_client, monkeypatch) -> None:
    import app.api.routes.health as health

    monkeypatch.setattr(health, "memory_limit_mb", lambda: 512)
    with session_scope() as s:
        s.add(PipelineRun(run_uuid="a" * 36, pipeline_version="t", status="FAILED", trigger="startup", started_at=datetime(2026, 12, 22, tzinfo=UTC),
                          stages={"ingest": {"status": "SUCCESS"}, "clean": {"status": "FAILED"}}, error_message="/secret/path/token=abc"))
    r = ready_client.get("/api/v1/health/ready")
    assert r.status_code == 503
    w = r.json()["checks"]["warehouse"]
    assert w["ok"] is False and w["error"] == "IOException" and w["reason"] == "missing"
    assert w["storage_writable"] is True and w["memory_limit_mb"] == 512 and w["pipeline_needs_mb"] == 1500
    assert w["problems"] == ["memory limit 512 MB is below the 1500 MB the first pipeline run needs"]
    assert w["last_pipeline_run"]["status"] == "FAILED" and w["last_pipeline_run"]["failed_stage"] == "clean"
    assert "secret" not in r.text and "token" not in r.text and str(get_settings().data_dir) not in r.text  # no error texts, no paths


def test_enough_memory_and_no_run_yet(ready_client, monkeypatch) -> None:
    import app.api.routes.health as health

    monkeypatch.setattr(health, "memory_limit_mb", lambda: 2048)
    w = ready_client.get("/api/v1/health/ready").json()["checks"]["warehouse"]
    assert "problems" not in w and w["last_pipeline_run"] is None


def test_existing_warehouse_makes_the_service_ready(ready_client) -> None:
    path = get_settings().duckdb_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as con:
        con.execute("create schema analytics; create table analytics.fact_orders as select 1 as order_id")
    r = ready_client.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["warehouse"] == {"ok": True, "fact_orders": 1}


def test_unreadable_warehouse_is_told_apart_from_a_missing_one(ready_client) -> None:
    path = get_settings().duckdb_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"this is not a duckdb file")
    w = ready_client.get("/api/v1/health/ready").json()["checks"]["warehouse"]
    assert w["ok"] is False and w["reason"] == "unreadable"


# ---------------------------------------------------------------------- the first-start pipeline
def test_pipeline_is_not_launched_where_it_cannot_succeed(monkeypatch, tmp_path) -> None:
    launched: list = []
    monkeypatch.setattr(asgi.subprocess, "Popen", lambda *a, **k: launched.append(a))
    monkeypatch.setattr(asgi, "warehouse_path", lambda: tmp_path / "missing.duckdb")
    monkeypatch.setenv("RUN_PIPELINE_IF_EMPTY", "true")
    for problem in ("memory limit 512 MB is below the 1500 MB the first pipeline run needs", "DATA_DIR is not writable by this process (uid 1000)"):
        monkeypatch.setattr(asgi, "pipeline_blocker", lambda p=problem: p)
        assert asgi.start_pipeline_if_needed() is None
    assert launched == []


def test_pipeline_blocker_reads_the_settings(monkeypatch, tmp_path) -> None:
    import app.core.storage as storage

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PIPELINE_MIN_MEMORY_MB", "1500")
    get_settings.cache_clear()
    try:
        monkeypatch.setattr(storage, "memory_limit_mb", lambda: 512)
        assert "512 MB" in asgi.pipeline_blocker()
        monkeypatch.setattr(storage, "memory_limit_mb", lambda: 2048)
        assert asgi.pipeline_blocker() is None
        monkeypatch.setenv("PIPELINE_MIN_MEMORY_MB", "0")  # the operator's override
        get_settings.cache_clear()
        monkeypatch.setattr(storage, "memory_limit_mb", lambda: 512)
        assert asgi.pipeline_blocker() is None
    finally:
        get_settings.cache_clear()
