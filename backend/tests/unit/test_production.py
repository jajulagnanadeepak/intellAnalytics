"""Production configuration: the ENVIRONMENT variable, what production mode changes, and what a deployment exposes.

These tests build the application in production mode against a throwaway SQLite database. They never connect to a
real deployment or a real database.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.database import Base, get_engine, session_scope
from app.services.auth_service import AuthService

KEY = "production-test-key-production-test-key-48chars"  # test value only, never a deployment secret
PASSWORD = "correct horse battery"


# ---------------------------------------------------------------------- the ENVIRONMENT variable
@pytest.mark.parametrize("typed", ["production", "Production", " production ", "PRODUCTION\n", '"production"', "'production'"])
def test_environment_is_read_as_typed_in_a_dashboard(typed) -> None:
    assert Settings(_env_file=None, environment=typed).environment == "production"
    assert Settings(_env_file=None, environment=typed).is_production


@pytest.mark.parametrize("wrong", ["prod", "production-1", "live", ""])
def test_unknown_environment_stops_the_start(wrong) -> None:
    with pytest.raises(ValidationError, match="ENVIRONMENT must be one of development, test, production"):
        Settings(_env_file=None, environment=wrong)


def test_environment_comes_from_the_ENVIRONMENT_variable(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert Settings(_env_file=None).is_production
    monkeypatch.setenv("environment", "production")  # Windows and pydantic-settings ignore the case of the name
    assert Settings(_env_file=None).is_production
    monkeypatch.delenv("ENVIRONMENT")
    monkeypatch.delenv("environment", raising=False)
    assert Settings(_env_file=None).environment == "development"  # the default when nothing is set


def test_production_defaults_are_the_safe_ones() -> None:
    s = Settings(_env_file=None, environment="production", secret_key=KEY)
    assert s.registration_open is False  # sign-up closed unless ALLOW_REGISTRATION says otherwise
    assert s.cors_origins == ""  # same origin only
    # Secrets never appear when settings are printed or logged.
    loud = Settings(_env_file=None, environment="production", secret_key=KEY, llm_api_key="llm-key-value", postgres_password="pg-password-value",
                    DATABASE_URL="postgresql://u:db-password-value@h:5432/d")
    for secret in (KEY, "llm-key-value", "pg-password-value", "db-password-value"):
        assert secret not in repr(loud) and secret not in str(loud)


def test_database_url_accepts_supabase_and_render_addresses() -> None:
    host = "postgres.ref:pw@pooler.example.com:5432/postgres?sslmode=require"
    for prefix in ("postgres://", "postgresql://"):
        url = Settings(_env_file=None, DATABASE_URL=prefix + host).database_url
        assert url == "postgresql+psycopg://" + host  # psycopg 3, the driver in requirements.txt
    explicit = "postgresql+psycopg://" + host
    assert Settings(_env_file=None, DATABASE_URL=explicit).database_url == explicit


# ---------------------------------------------------------------------- the application in production mode
@pytest.fixture(scope="module")
def production(tmp_path_factory):
    root = tmp_path_factory.mktemp("production")
    with pytest.MonkeyPatch.context() as mp:
        for k, v in {"ENVIRONMENT": "production", "SECRET_KEY": KEY, "DATABASE_URL": f"sqlite:///{root / 'meta.db'}", "DATA_DIR": str(root / "data"),
                     "WARM_CACHE": "false", "LOG_JSON": "false", "LLM_PROVIDER": "none", "ALLOW_REGISTRATION": "false"}.items():
            mp.setenv(k, v)
        get_settings.cache_clear()
        get_engine.cache_clear()
        Base.metadata.create_all(get_engine())
        settings = get_settings()
        with session_scope() as s:
            AuthService(s, settings).create("admin@prod.example", "Admin", "admin", PASSWORD)
        from app.main import create_app
        yield TestClient(create_app())
    get_settings.cache_clear()
    get_engine.cache_clear()


def test_health_reports_production(production) -> None:
    for path in ("/health", "/api/v1/health"):
        body = production.get(path).json()
        assert body["status"] == "ok" and body["environment"] == "production"


def test_database_is_reachable_in_production_mode(production) -> None:
    r = production.get("/api/v1/health/ready")
    assert r.json()["checks"]["database"] == {"ok": True}
    # No warehouse in this test: readiness must say so rather than claim to be ready.
    assert r.status_code == 503 and r.json()["checks"]["warehouse"]["ok"] is False


def test_api_reference_is_published(production) -> None:
    spec = production.get("/api/openapi.json")
    assert spec.status_code == 200 and spec.json()["openapi"].startswith("3.")
    docs = production.get("/api/docs")
    assert docs.status_code == 200 and "swagger-ui" in docs.text
    # The usual FastAPI addresses lead to the same place.
    for old, new in (("/docs", "/api/docs"), ("/openapi.json", "/api/openapi.json")):
        r = production.get(old, follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == new
    assert production.get("/docs").status_code == 200


def test_the_reference_holds_no_secrets(production) -> None:
    text = production.get("/api/openapi.json").text
    assert KEY not in text and "sqlite:///" not in text


def test_every_router_is_registered(production) -> None:
    paths = set(production.get("/api/openapi.json").json()["paths"])
    expected = {
        "/health", "/health/ready", "/api/v1/health", "/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/config", "/api/v1/auth/me",
        "/api/v1/dashboard/kpis", "/api/v1/dashboard/breakdown", "/api/v1/analytics/forecast", "/api/v1/analytics/unit-economics/summary",
        "/api/v1/data-quality/score", "/api/v1/pipeline/runs", "/api/v1/sql/schema", "/api/v1/assistant/ask", "/api/v1/users", "/api/v1/views",
        "/api/v1/schedules", "/api/v1/audit", "/api/v1/freshness", "/api/v1/glossary",
    }
    assert expected <= paths, sorted(expected - paths)
    assert all(p.startswith("/api/v1/") or p in ("/health", "/health/ready") for p in paths)
    assert not any(p in paths for p in ("/docs", "/openapi.json"))  # redirects are not part of the API


def test_production_sessions_use_secure_cookies(production) -> None:
    r = production.post("/api/v1/auth/login", json={"email": "admin@prod.example", "password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_sign_up_follows_ALLOW_REGISTRATION_in_production(production) -> None:
    assert production.get("/api/v1/auth/config").json()["registration_open"] is False
    r = production.post("/api/v1/auth/register", json={"email": "new@prod.example", "full_name": "New", "password": PASSWORD, "accept_terms": True})
    assert r.status_code == 403


def test_production_does_not_start_without_a_strong_key(monkeypatch) -> None:
    from app.main import create_app

    monkeypatch.setenv("ENVIRONMENT", "production")
    for key in ("", "too-short"):
        monkeypatch.setenv("SECRET_KEY", key)
        get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="SECRET_KEY"):
            create_app()
    get_settings.cache_clear()


def test_render_without_production_mode_is_reported(monkeypatch) -> None:
    import app.main as main

    warnings: list[str] = []
    # create_app() reconfigures logging, so capture the call itself rather than a log handler.
    monkeypatch.setattr(main.log, "warning", lambda msg, *args, **kw: warnings.append(msg % args))
    monkeypatch.setenv("RENDER", "true")
    for environment, warned in (("development", True), ("production", False)):
        warnings.clear()
        monkeypatch.setenv("ENVIRONMENT", environment)
        monkeypatch.setenv("SECRET_KEY", KEY)
        get_settings.cache_clear()
        try:
            main.create_app()
        finally:
            get_settings.cache_clear()
        assert any("set ENVIRONMENT=production" in w for w in warnings) is warned, environment
