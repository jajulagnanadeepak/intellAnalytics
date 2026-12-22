"""Analytical modelling stage: run dbt (dbt-duckdb) to build the star schema in DuckDB.

dbt runs in a child process so that its DuckDB connection is fully released
when it finishes (DuckDB allows only one read-write process per file), and so
that the API or tests can open the warehouse right afterwards.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from app.core.config import Settings
from app.core.exceptions import PipelineError
from app.core.logging import get_logger

log = get_logger(__name__)


def _drop_disk_cache(live: Path) -> None:
    """Saved analysis results belong to the old warehouse; their keys no longer match, so remove the files."""
    import shutil

    from app.core.cache import disk_cache_dir

    shutil.rmtree(disk_cache_dir(live), ignore_errors=True)


def _publish(built: Path, live: Path, timeout_seconds: float = 60) -> None:
    """Swap the new warehouse in. Readers hold the file for milliseconds; Windows refuses the swap meanwhile, so retry."""
    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            built.replace(live)
            _drop_disk_cache(live)
            return
        except PermissionError as exc:
            if time.monotonic() > deadline:
                raise PipelineError("The new warehouse was built but the old file is still in use", details={"path": str(live)}) from exc
            time.sleep(0.1)


def run_dbt_build(settings: Settings, timeout_seconds: int = 900) -> dict:
    """Run ``dbt build`` (models + tests) and return a summary. Raises on any failure."""
    project_dir = Path(settings.dbt_project_dir).resolve()
    # Build beside the live file and swap at the end, so the API keeps serving the old results and a failed
    # build changes nothing. The file name must stay the same: DuckDB stores it as catalog name inside views.
    build_path = settings.processed_dir.resolve() / "build" / settings.duckdb_filename
    build_path.parent.mkdir(parents=True, exist_ok=True)
    for leftover in build_path.parent.glob(f"{settings.duckdb_filename}*"):
        leftover.unlink()
    env = {
        **os.environ,
        "ZIPPTO_CLEANED_DIR": str(settings.cleaned_dir.resolve()),
        "ZIPPTO_STAGING_DIR": str(settings.staging_dir.resolve()),
        "ZIPPTO_QUARANTINE_DIR": str(settings.quarantine_dir.resolve()),
        "ZIPPTO_DUCKDB_PATH": str(build_path),
        "DO_NOT_TRACK": "1",
    }
    target = settings.processed_dir.resolve() / "dbt_target"
    cmd = [sys.executable, "-m", "dbt.cli.main", "build", "--project-dir", str(project_dir), "--profiles-dir", str(project_dir),
           "--target-path", str(target), "--log-path", str(target / "logs"), "--no-use-colors"]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_seconds, cwd=project_dir)
    nodes = []
    results_file = target / "run_results.json"
    if results_file.exists():
        for r in json.loads(results_file.read_text()).get("results", []):
            uid = r["unique_id"]
            nodes.append({"node": uid.split(".")[-1] if uid.startswith("model") else uid.split(".")[2], "type": uid.split(".")[0], "status": r["status"]})
    summary = {
        "success": proc.returncode == 0,
        "models": sum(1 for n in nodes if n["type"] == "model"),
        "tests": sum(1 for n in nodes if n["type"] == "test"),
        "failed": [n for n in nodes if n["status"] not in ("success", "pass")],
    }
    log.info("dbt build finished", extra={k: v for k, v in summary.items() if k != "failed"})
    if proc.returncode != 0:
        raise PipelineError("dbt build failed", details={"failed": summary["failed"], "stdout_tail": proc.stdout[-3000:]})
    _publish(build_path, settings.duckdb_path.resolve())
    return summary
