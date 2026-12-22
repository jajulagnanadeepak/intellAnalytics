"""Liveness and readiness probes."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.database import check_database, duckdb_connection, session_scope
from app.core.storage import memory_limit_mb, memory_problem, writable_problem
from app.pipelines.run import PIPELINE_VERSION
from app.schemas.data_quality import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Liveness: the process is up."""
    return HealthResponse(status="ok", app=settings.app_name, environment=settings.environment, version=PIPELINE_VERSION)


@router.get("/health/ready", response_model=ReadinessResponse)
def ready(settings: Settings = Depends(get_settings)) -> JSONResponse:
    """Readiness: metadata database reachable and analytical warehouse built."""
    checks: dict = {}
    try:
        checks["database"] = {"ok": check_database()}
    except Exception as exc:  # report, don't raise
        checks["database"] = {"ok": False, "error": type(exc).__name__}
    try:
        with duckdb_connection(settings.duckdb_path) as con:
            n = con.execute("select count(*) from analytics.fact_orders").fetchone()[0]
        checks["warehouse"] = {"ok": True, "fact_orders": n}
    except Exception as exc:
        checks["warehouse"] = {"ok": False, "error": type(exc).__name__, **_why_no_warehouse(settings, database_ok=checks["database"]["ok"])}
    ok = all(c["ok"] for c in checks.values())
    body = ReadinessResponse(status="ready" if ok else "not_ready", checks=checks)
    return JSONResponse(status_code=200 if ok else 503, content=body.model_dump())


def _why_no_warehouse(settings: Settings, *, database_ok: bool) -> dict:
    """What an operator needs to see why the warehouse is missing. Facts only, no paths, no error texts, no secrets."""
    limit = memory_limit_mb()
    storage = writable_problem(settings.data_dir)
    found: dict = {
        "reason": "missing" if not settings.duckdb_path.exists() else "unreadable",
        "storage_writable": storage is None,
        "memory_limit_mb": limit,
        "pipeline_needs_mb": settings.pipeline_min_memory_mb,
    }
    problems = [p for p in (storage, memory_problem(limit, settings.pipeline_min_memory_mb)) if p]
    if problems:
        found["problems"] = problems
    if database_ok:
        found["last_pipeline_run"] = _last_run()
    return found


def _last_run() -> dict | None:
    from sqlalchemy import select

    from app.models import PipelineRun

    try:
        with session_scope() as s:
            run = s.scalar(select(PipelineRun).order_by(PipelineRun.id.desc()).limit(1))
            if run is None:
                return None
            failed = [stage for stage, info in (run.stages or {}).items() if isinstance(info, dict) and info.get("status") == "FAILED"]
            return {"status": run.status, "started_at": run.started_at.isoformat() if run.started_at else None,
                    "finished_at": run.finished_at.isoformat() if run.finished_at else None, "failed_stage": failed[0] if failed else None}
    except Exception as exc:
        return {"status": "unknown", "error": type(exc).__name__}
