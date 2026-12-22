"""Running on a 512 MB server: saved analyses, the build's pipeline record, and refusing work that would end the process."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from app.core import cache
from app.core.config import get_settings
from app.core.database import Base, get_engine
from app.core.memory import release_memory
from app.models import DataQualityIssue, DataQualityMetric, FileIngestion, IngestionErrorLog, PipelineRun
from app.services.build_import import build_db_path, import_build_run


# ---------------------------------------------------------------------- saved analyses
class _Warehouse:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.settings_key = (1, 2, 3)


class _Service:
    calls = 0

    def __init__(self, path: Path) -> None:
        self.warehouse = _Warehouse(path)

    @cache.cached_analysis
    def slow(self, x: int) -> dict:
        type(self).calls += 1
        return {"x": x, "values": list(range(5))}


@pytest.fixture
def warehouse_file(tmp_path):
    path = tmp_path / "processed" / "warehouse.duckdb"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"w" * 100)
    cache.clear_cache()
    _Service.calls = 0
    yield path
    cache.clear_cache()


def test_results_are_saved_and_reused_by_a_new_process(warehouse_file) -> None:
    assert _Service(warehouse_file).slow(1) == {"x": 1, "values": [0, 1, 2, 3, 4]}
    assert _Service.calls == 1
    assert len(list(cache.disk_cache_dir(warehouse_file).glob("*.pkl"))) == 1
    cache.clear_cache()  # what a restart does to the memory cache
    assert _Service(warehouse_file).slow(1) == {"x": 1, "values": [0, 1, 2, 3, 4]}
    assert _Service.calls == 1  # read from disk, not computed again
    _Service(warehouse_file).slow(2)
    assert _Service.calls == 2  # other arguments are other results


def test_saved_results_survive_the_loss_of_sub_second_file_times(warehouse_file) -> None:
    """Image layers keep whole seconds only; a result saved during the build must still be found."""
    st = warehouse_file.stat()
    os.utime(warehouse_file, ns=(st.st_atime_ns, (st.st_mtime_ns // 10**9) * 10**9 + 123_456_789))
    _Service(warehouse_file).slow(1)
    cache.clear_cache()
    os.utime(warehouse_file, ns=(st.st_atime_ns, (st.st_mtime_ns // 10**9) * 10**9))  # as the image restores it
    _Service(warehouse_file).slow(1)
    assert _Service.calls == 1


def test_a_rebuilt_warehouse_never_reuses_old_results(warehouse_file) -> None:
    _Service(warehouse_file).slow(1)
    cache.clear_cache()
    warehouse_file.write_bytes(b"w" * 200)  # a new warehouse: other size (and time)
    _Service(warehouse_file).slow(1)
    assert _Service.calls == 2


def test_publishing_a_warehouse_removes_saved_results(tmp_path, warehouse_file) -> None:
    from app.pipelines.modeling import _publish

    _Service(warehouse_file).slow(1)
    built = tmp_path / "new.duckdb"
    built.write_bytes(b"n" * 50)
    _publish(built, warehouse_file)
    assert not cache.disk_cache_dir(warehouse_file).exists()


def test_a_damaged_saved_result_is_computed_again(warehouse_file) -> None:
    _Service(warehouse_file).slow(1)
    for f in cache.disk_cache_dir(warehouse_file).glob("*.pkl"):
        f.write_bytes(b"not a pickle")
    cache.clear_cache()
    assert _Service(warehouse_file).slow(1)["x"] == 1
    assert _Service.calls == 2


def test_live_analyses_run_one_at_a_time_without_deadlock(warehouse_file) -> None:
    """Two threads, each needing the other's analysis inside its own: must finish, and never overlap."""
    running, overlap = [0], [False]

    class Nested:
        def __init__(self) -> None:
            self.warehouse = _Warehouse(warehouse_file)

        @cache.cached_analysis
        def inner(self, k: str) -> str:
            running[0] += 1
            overlap[0] |= running[0] > 1
            time.sleep(0.05)
            running[0] -= 1
            return k

        @cache.cached_analysis
        def outer(self, a: str, b: str) -> str:
            return self.inner(a) + self.inner(b)

    threads = [threading.Thread(target=Nested().outer, args=args) for args in (("a", "b"), ("b", "a"), ("a", "c"), ("c", "b"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert not any(t.is_alive() for t in threads), "deadlock"
    assert not overlap[0]


# ---------------------------------------------------------------------- the build's pipeline record
def _build_db(data_dir: Path, run_uuid: str = "b" * 36) -> None:
    engine = create_engine(f"sqlite:///{build_db_path(data_dir)}")
    Base.metadata.create_all(engine)
    from sqlalchemy.orm import Session

    with Session(engine) as s:
        run = PipelineRun(run_uuid=run_uuid, pipeline_version="t", status="SUCCESS", trigger="build", stages={"clean": {"status": "SUCCESS"}})
        failed = PipelineRun(run_uuid="f" * 36, pipeline_version="t", status="FAILED", trigger="build")
        s.add_all([failed, run])
        s.flush()
        f = FileIngestion(run_id=run.id, dataset="orders", file_name="orders.csv", file_path="/x", file_format="csv", file_size_bytes=1, sha256="s",
                          status="SUCCESS", row_count=10)
        s.add(f)
        s.flush()
        s.add(IngestionErrorLog(file_ingestion_id=f.id, error_type="type", message="m"))
        s.add(DataQualityIssue(run_id=run.id, issue_key="dup", issue_number=1, title="Duplicates", dataset="orders", original_row_count=10, affected_records=2,
                               detection_method="d", cleaning_rule="c", action="a", remaining_records=8, validation_passed=True, validation_detail="ok"))
        s.add(DataQualityMetric(run_id=run.id, metric_name="score", payload={"score": 99.0}))
        s.commit()
    engine.dispose()


@pytest.fixture
def target(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'runtime.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _count(engine, model) -> int:
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(model.__table__)).scalar()


def test_build_run_is_imported_once_with_its_details(tmp_path, target) -> None:
    _build_db(tmp_path)
    assert import_build_run(tmp_path, target).startswith("imported build run " + "b" * 36)
    assert [_count(target, m) for m in (PipelineRun, FileIngestion, IngestionErrorLog, DataQualityIssue, DataQualityMetric)] == [1, 1, 1, 1, 1]
    with target.connect() as c:
        run_id = c.execute(select(PipelineRun.id)).scalar()
        assert c.execute(select(FileIngestion.run_id)).scalar() == run_id  # child rows point at the new id
        assert c.execute(select(PipelineRun.status)).scalar() == "SUCCESS"  # only the successful run
    # A restart (Render cold start) must not add it again.
    assert "already recorded" in import_build_run(tmp_path, target)
    assert _count(target, PipelineRun) == 1


def test_nothing_to_import(tmp_path, target) -> None:
    assert import_build_run(tmp_path, target) == "skipped: no build metadata in this image"


def test_a_failed_import_leaves_nothing_behind(tmp_path, target, monkeypatch) -> None:
    import app.services.build_import as bi

    _build_db(tmp_path)
    real = bi._copy

    def fail_on_issues(src, dst, table, where, remap):
        if table.name == "dq_issues":
            raise RuntimeError("connection lost")
        return real(src, dst, table, where, remap)

    monkeypatch.setattr(bi, "_copy", fail_on_issues)
    with pytest.raises(RuntimeError):
        import_build_run(tmp_path, target)
    assert _count(target, PipelineRun) == 0 and _count(target, FileIngestion) == 0  # one transaction


# ---------------------------------------------------------------------- refusing what would end the process
@pytest.fixture
def small_server(tmp_path, monkeypatch):
    for k, v in {"DATABASE_URL": f"sqlite:///{tmp_path / 'meta.db'}", "DATA_DIR": str(tmp_path / "data"), "ENVIRONMENT": "test", "WARM_CACHE": "false",
                 "LOG_JSON": "false", "SECRET_KEY": "free-plan-test-key-free-plan-test-key-xx", "PIPELINE_MIN_MEMORY_MB": "1500"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    get_engine.cache_clear()
    Base.metadata.create_all(get_engine())
    yield
    get_settings.cache_clear()
    get_engine.cache_clear()


def test_manual_pipeline_run_is_refused_on_a_small_server(small_server, monkeypatch) -> None:
    import app.api.routes.pipeline as pipeline_routes
    from app.core.database import session_scope
    from app.core.security import create_token
    from app.main import create_app
    from app.services.auth_service import AuthService

    started: list = []
    monkeypatch.setattr(pipeline_routes.threading, "Thread", lambda *a, **k: started.append(1))
    monkeypatch.setattr(pipeline_routes, "memory_limit_mb", lambda: 512)
    with session_scope() as s:
        u = AuthService(s, get_settings()).create("analyst@free.example", "A", "data_analyst", "x" * 12)
        token = create_token(get_settings(), u.id, u.token_version)
    client = TestClient(create_app(), headers={"Authorization": f"Bearer {token}"})
    r = client.post("/api/v1/pipeline/runs")
    assert r.status_code == 503 and r.json()["error"]["code"] == "insufficient_resources"
    assert r.json()["error"]["details"] == {"memory_limit_mb": 512, "needed_mb": 1500}
    assert started == []  # nothing was started


def test_prebuild_never_touches_a_real_database(monkeypatch) -> None:
    from app import cli
    from app.core.config import Settings

    with pytest.raises(SystemExit, match="SQLite"):
        cli.prebuild(Settings(_env_file=None, DATABASE_URL="postgresql://u:p@db.example:5432/prod"))


def test_account_commands_stay_small() -> None:
    """On a 512 MB server the CLI runs next to the API; it must not load the analytics stack."""
    code = "import sys, app.cli; print([m for m in ('pandas', 'duckdb', 'scipy', 'statsmodels', 'pyarrow') if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"


def test_release_memory_is_safe_everywhere() -> None:
    assert release_memory() in (True, False)  # True on glibc (Linux), False elsewhere; never an error
