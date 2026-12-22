"""Application exception hierarchy and FastAPI handlers."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, OperationalError

from app.core.logging import get_logger

log = get_logger(__name__)


class ZipptoError(Exception):
    """Base class for all domain errors."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(ZipptoError):
    status_code = 404
    code = "not_found"


class DataNotReadyError(ZipptoError):
    """Raised when the API is asked for results before the pipeline has run."""

    status_code = 503
    code = "data_not_ready"


class AuthenticationError(ZipptoError):
    status_code = 401
    code = "not_authenticated"


class PermissionDeniedError(ZipptoError):
    status_code = 403
    code = "forbidden"


class TooManyAttemptsError(ZipptoError):
    status_code = 429
    code = "too_many_attempts"


class ConflictError(ZipptoError):
    status_code = 409
    code = "conflict"


class UnsafeQueryError(ZipptoError):
    """The SQL is not a permitted read-only query."""

    status_code = 422
    code = "query_not_allowed"


class QueryFailedError(ZipptoError):
    status_code = 422
    code = "query_failed"


class InsufficientResourcesError(ZipptoError):
    """The server is too small for the requested work; running it anyway would end the process."""

    status_code = 503
    code = "insufficient_resources"


class LanguageModelError(ZipptoError):
    status_code = 502
    code = "language_model_unavailable"


class SchemaValidationError(ZipptoError):
    status_code = 422
    code = "schema_validation_failed"


class IngestionError(ZipptoError):
    code = "ingestion_failed"


class PipelineError(ZipptoError):
    code = "pipeline_failed"


def register_exception_handlers(app: FastAPI) -> None:
    """Map domain errors and unexpected errors to consistent JSON responses."""

    @app.exception_handler(ZipptoError)
    async def _domain(request: Request, exc: ZipptoError) -> JSONResponse:
        log.warning("domain error", extra={"code": exc.code, "path": request.url.path, "error": exc.message})
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(DBAPIError)
    async def _database(request: Request, exc: Exception) -> JSONResponse:
        # Connection refused, wrong credentials, database missing: say the service is down, keep the cause in the log.
        log.error("metadata database unavailable", extra={"path": request.url.path, "error": type(exc).__name__}, exc_info=exc)
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "database_unavailable", "message": "The service is temporarily unavailable. Try again in a minute.", "details": {}}},
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", extra={"path": request.url.path})
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Internal server error", "details": {}}},
        )
