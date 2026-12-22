"""Liveness and readiness probes."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.database import check_database, duckdb_connection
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
        checks["warehouse"] = {"ok": False, "error": type(exc).__name__}
    ok = all(c["ok"] for c in checks.values())
    body = ReadinessResponse(status="ready" if ok else "not_ready", checks=checks)
    return JSONResponse(status_code=200 if ok else 503, content=body.model_dump())
