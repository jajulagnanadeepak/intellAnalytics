"""Raw-layer protection and quality score."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import IngestionError
from app.pipelines.acquisition import acquire_dataset
from app.pipelines.quality import quality_dimensions


def _settings(tmp_path: Path, zip_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", dataset_url="http://127.0.0.1:9/ds.zip", dataset_zip_path=zip_path, dataset_name="ds")


def _zip(path: Path, files: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return path


def test_acquire_extracts_read_only_and_skips_unsafe_paths(tmp_path: Path) -> None:
    z = _zip(tmp_path / "ds.zip", {"a.csv": "x\n1\n", "../evil.csv": "bad", ".git/config": "bad"})
    res = acquire_dataset(_settings(tmp_path, z))
    assert set(res.files) == {"a.csv"} and res.source == "local"
    target = tmp_path / "data" / "raw" / "ds" / "a.csv"
    assert target.exists() and not (target.stat().st_mode & 0o222)
    assert not (tmp_path / "data" / "raw" / "evil.csv").exists()


def test_acquire_is_idempotent_and_refuses_to_overwrite(tmp_path: Path) -> None:
    z = _zip(tmp_path / "ds.zip", {"a.csv": "x\n1\n"})
    s = _settings(tmp_path, z)
    acquire_dataset(s)
    assert acquire_dataset(s).source == "existing"
    archived = tmp_path / "data" / "raw" / "_archive" / "ds.zip"
    archived.unlink()
    _zip(tmp_path / "ds2.zip", {"a.csv": "x\n2\n"})
    with pytest.raises(IngestionError):
        acquire_dataset(_settings(tmp_path, tmp_path / "ds2.zip"))


def test_quality_score_definition() -> None:
    d = quality_dimensions(total=100, duplicate_rows=10, invalid_rows=0, inconsistent_rows=50, missing_required_cells=0, required_cells=1000)
    assert d["uniqueness"] == 0.9 and d["consistency"] == 0.5 and d["score"] == pytest.approx(85.0)
    assert quality_dimensions(0, 0, 0, 0, 0, 0)["score"] == 100.0
