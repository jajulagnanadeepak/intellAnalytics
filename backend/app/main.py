"""FastAPI application factory."""
from __future__ import annotations

import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import RedirectResponse

from app.api.routes import analytics, data_quality, health, pipeline, platform, workspace
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.security import signing_key
from app.services.auth_service import ensure_dev_admin
from app.services.warmup import warm_in_background

log = get_logger("app.access")


def create_app() -> FastAPI:
    """Build the API application."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            log.info("development administrator", extra={"result": ensure_dev_admin(settings)})
        except Exception as exc:  # a missing database must not stop the API from starting; /health/ready reports it
            log.warning("development administrator not created", extra={"error": type(exc).__name__})
        warm_in_background(settings)
        yield

    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        # Under /api so the same address works through the Vite proxy, nginx and Vercel rewrites.
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        version="3.0.0",
        description="Decision intelligence API for Zippto Night Owl. Sign in at /api/v1/auth/login (browser) or /api/v1/auth/token (API clients).",
    )
    if os.environ.get("RENDER") and not settings.is_production:
        # Render sets RENDER=true in every service. A public deployment in development mode has insecure cookies.
        log.warning("running on Render with ENVIRONMENT=%s; set ENVIRONMENT=production in the service settings", settings.environment)
    signing_key(settings)  # fail at start, not at the first login
    register_exception_handlers(app)
    app.add_middleware(GZipMiddleware, minimum_size=1_000)
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE"],
                           allow_headers=["content-type", "authorization", "x-requested-with"])

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        log.info("request", extra={"request_id": request_id, "method": request.method, "path": request.url.path,
                                   "status": response.status_code, "ms": round((time.perf_counter() - start) * 1000, 1)})
        return response

    # The reference lives under /api (see docs_url); the usual FastAPI addresses lead there.
    @app.get("/docs", include_in_schema=False)
    def docs_redirect() -> RedirectResponse:
        return RedirectResponse(app.docs_url or "/api/docs", status_code=307)

    @app.get("/openapi.json", include_in_schema=False)
    def openapi_redirect() -> RedirectResponse:
        return RedirectResponse(app.openapi_url or "/api/openapi.json", status_code=307)

    app.include_router(health.router)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(data_quality.router, prefix="/api/v1")
    app.include_router(pipeline.router, prefix="/api/v1")
    app.include_router(analytics.router, prefix="/api/v1")
    app.include_router(platform.auth, prefix="/api/v1")
    app.include_router(platform.router, prefix="/api/v1")
    app.include_router(workspace.router, prefix="/api/v1")
    return app


app = create_app()
