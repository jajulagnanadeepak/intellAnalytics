"""Shared pytest fixtures."""
from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import REPO_ROOT, get_settings
from app.core.database import get_engine


def _find_dataset_zip() -> Path | None:
    env = os.environ.get("DATASET_ZIP_PATH")
    if env and Path(env).exists():
        return Path(env)
    archived = sorted((REPO_ROOT / "data" / "raw" / "_archive").glob("*.zip"))
    return archived[0] if archived else None


@pytest.fixture(scope="session")
def dataset_zip() -> Path:
    path = _find_dataset_zip()
    if path is None:
        pytest.skip("Night Owl dataset zip not available (set DATASET_ZIP_PATH or run scripts/download_dataset.sh)")
    return path


@pytest.fixture(scope="session")
def pipeline_env(tmp_path_factory: pytest.TempPathFactory, dataset_zip: Path) -> Iterator[dict]:
    """Isolated data folder + metadata database, migrated with Alembic, with one full pipeline run."""
    from alembic.config import Config

    from alembic import command
    from app.pipelines.run import run_pipeline

    work = tmp_path_factory.mktemp("zippto")
    db_url = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{work / 'meta.db'}")
    saved = {k: os.environ.get(k) for k in ("DATA_DIR", "DATABASE_URL", "DATASET_ZIP_PATH", "DATASET_URL", "LOG_JSON",
                                               "BOOTSTRAP_REPLICATES", "PERMUTATION_REPLICATES", "WARM_CACHE")}
    os.environ.update({
        "DATA_DIR": str(work / "data"),
        "DATABASE_URL": db_url,
        "DATASET_ZIP_PATH": str(dataset_zip),
        # A URL that fails fast, so the test exercises the local-zip fallback deterministically.
        "DATASET_URL": "http://127.0.0.1:9/zippto_night_owl_v1.1.zip",
        "LOG_JSON": "false",
        # Fewer resamples than production (2,000): point estimates are identical, intervals slightly noisier.
        "BOOTSTRAP_REPLICATES": "500",
        "PERMUTATION_REPLICATES": "500",
        "WARM_CACHE": "false",
    })
    get_settings.cache_clear()
    get_engine.cache_clear()
    if db_url.startswith("postgresql"):
        import app.models  # noqa: F401
        from app.core.database import Base
        Base.metadata.drop_all(get_engine(db_url))
        with get_engine(db_url).begin() as conn:
            conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.attributes["database_url"] = db_url
    command.upgrade(cfg, "head")
    summary = run_pipeline(get_settings(), trigger="test")
    yield {"settings": get_settings(), "summary": summary, "work": work, "db_url": db_url}
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    get_settings.cache_clear()
    get_engine.cache_clear()
    shutil.rmtree(work / "data", ignore_errors=True)


@pytest.fixture(scope="session")
def client(pipeline_env):
    """API client signed in as administrator, against the full dataset."""
    from fastapi.testclient import TestClient

    from app.core.database import session_scope
    from app.core.security import create_token
    from app.main import create_app
    from app.services.auth_service import AuthService

    with session_scope() as s:
        admin = AuthService(s, pipeline_env["settings"]).create("admin@test.example", "Admin", "admin", "integration-password")
        token = create_token(pipeline_env["settings"], admin.id, admin.token_version)
    return TestClient(create_app(), headers={"Authorization": f"Bearer {token}"})
