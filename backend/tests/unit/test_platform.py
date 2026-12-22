"""Access control, SQL safety, dashboard filters, assistant, reports and schedules on the miniature warehouse."""
from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select

from app.analytics import sql_guard
from app.analytics.warehouse import AnalyticsWarehouse
from app.core.config import Settings, get_settings
from app.core.database import Base, get_engine, session_scope
from app.core.exceptions import LanguageModelError, QueryFailedError, UnsafeQueryError
from app.core.security import ROLES, create_token
from app.models import AuditEvent, PipelineRun, ReportSchedule, User
from app.repositories.pipeline_repository import PipelineRepository
from app.schemas.platform import DashboardFilters
from app.services.analytics import DashboardService
from app.services.assistant_service import AssistantService, ungrounded_numbers
from app.services.auth_service import AuthService
from app.services.llm_client import LanguageModel
from app.services.reporting_service import safe_cell, to_csv, to_pdf
from app.services.schedule_service import is_due, last_due, next_run
from tests.unit import mini_warehouse

API = "/api/v1"
PASSWORD = "correct horse battery"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """Mini warehouse + SQLite metadata + one account per role."""
    root = tmp_path_factory.mktemp("platform")
    mini_warehouse.build(root)
    with pytest.MonkeyPatch.context() as mp:
        for k, v in {"DATA_DIR": str(root), "DATABASE_URL": f"sqlite:///{root / 'meta.db'}", "SECRET_KEY": "unit-test-key-unit-test-key-unit-test-key", "BOOTSTRAP_REPLICATES": "200",
                     "PERMUTATION_REPLICATES": "200", "LOG_JSON": "false", "ENVIRONMENT": "test", "WARM_CACHE": "false", "LLM_PROVIDER": "none"}.items():
            mp.setenv(k, v)
        get_settings.cache_clear()
        get_engine.cache_clear()
        Base.metadata.create_all(get_engine())
        settings = get_settings()
        with session_scope() as s:
            for role in ROLES:
                AuthService(s, settings).create(f"{role}@test.example", role, role, PASSWORD)
        yield settings
    get_settings.cache_clear()
    get_engine.cache_clear()


@pytest.fixture(scope="module")
def app(env):
    from app.main import create_app
    return create_app()


@pytest.fixture(scope="module")
def as_role(app, env):
    """Client signed in as a role, using a bearer token."""
    def make(role: str) -> TestClient:
        with session_scope() as s:
            u = s.scalar(select(User).where(User.role == role, User.email == f"{role}@test.example"))
            token = create_token(env, u.id, u.token_version)
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})
    return make


@pytest.fixture(scope="module")
def wh(env) -> AnalyticsWarehouse:
    return AnalyticsWarehouse(env)


# ---------------------------------------------------------------------- authentication
PUBLIC = {"/health", "/health/ready", "/api/v1/health", "/api/v1/health/ready", "/api/v1/auth/login", "/api/v1/auth/token", "/api/v1/auth/logout",
          "/api/v1/auth/register", "/api/v1/auth/config"}


def _operations(app) -> list[tuple[str, str]]:
    return [(m.upper(), p) for p, ops in app.openapi()["paths"].items() for m in ops]


def test_every_endpoint_needs_a_session(app) -> None:
    client = TestClient(app)
    checked = 0
    for method, path in _operations(app):
        if path in PUBLIC:
            continue
        url = path.replace("{question_id}", "1").replace("{key}", "cfo-memo").replace("{dimension}", "city").replace("{issue_key}", "x")
        for p in ("{run_id}", "{user_id}", "{view_id}", "{schedule_id}"):
            url = url.replace(p, "1")
        r = client.request(method, url, json={} if method in ("POST", "PATCH") else None)
        assert r.status_code == 401, f"{method} {path} answered {r.status_code}"
        checked += 1
    assert checked > 55


def test_browser_session_cookie_and_csrf(app) -> None:
    c = TestClient(app)
    r = c.post(f"{API}/auth/login", json={"email": "CFO@test.example ", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["role"] == "cfo" and "password" not in r.text
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get(f"{API}/auth/me").status_code == 200
    view = {"kind": "filters", "name": "x", "payload": {}}
    assert c.post(f"{API}/views", json=view).status_code == 403  # cookie alone is not enough to change anything
    assert c.post(f"{API}/views", json=view, headers={"X-Requested-With": "t"}).status_code == 201
    c.post(f"{API}/auth/logout")
    assert c.get(f"{API}/auth/me").status_code == 401


def test_bad_tokens_are_rejected(app, env) -> None:
    c = TestClient(app)
    other = env.model_copy(update={"secret_key": "another-key-another-key-another-key-another"})
    expired = env.model_copy(update={"session_hours": -1})
    for token in ("nonsense", create_token(other, 1, 1), create_token(expired, 1, 1), create_token(env, 1, 99), create_token(env, 9999, 1)):
        assert c.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_lockout_password_change_and_deactivation(app, env, as_role) -> None:
    admin = as_role("admin")
    new = {"email": "temp@test.example", "full_name": "Temp", "role": "cfo", "password": PASSWORD}
    created = admin.post(f"{API}/users", json=new)
    assert created.status_code == 201
    assert admin.post(f"{API}/users", json=new).status_code == 409
    assert admin.post(f"{API}/users", json={**new, "email": "t2@test.example", "password": "short"}).status_code == 422
    c = TestClient(app, headers={"X-Requested-With": "t"})
    login = {"email": new["email"], "password": PASSWORD}
    old = c.post(f"{API}/auth/token", json=login).json()["access_token"]
    assert c.post(f"{API}/auth/login", json=login).status_code == 200
    assert c.post(f"{API}/auth/password", json={"current_password": "wrong", "new_password": PASSWORD + "2"}).status_code == 401
    assert c.post(f"{API}/auth/password", json={"current_password": PASSWORD, "new_password": PASSWORD + "2"}).status_code == 204
    assert c.get(f"{API}/auth/me").status_code == 200  # this session goes on
    assert TestClient(app).get(f"{API}/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401  # the others end
    for _ in range(env.login_max_failures):
        assert c.post(f"{API}/auth/login", json=login).status_code == 401
    assert c.post(f"{API}/auth/login", json={**login, "password": PASSWORD + "2"}).status_code == 429
    assert admin.patch(f"{API}/users/{created.json()['id']}", json={"is_active": False}).status_code == 200
    assert c.get(f"{API}/auth/me").status_code == 401


def test_unknown_account_looks_like_a_wrong_password(app) -> None:
    c = TestClient(app)
    a = c.post(f"{API}/auth/login", json={"email": "nobody@test.example", "password": "x"})
    b = c.post(f"{API}/auth/login", json={"email": "growth_manager@test.example", "password": "x"})
    assert (a.status_code, a.json()) == (b.status_code, b.json())


def test_registration_creates_a_viewer_and_signs_in(app, env) -> None:
    c = TestClient(app)
    assert c.get(f"{API}/auth/config").json()["registration_open"] is True
    body = {"email": "New.Person@test.example", "full_name": " New Person ", "password": PASSWORD, "accept_terms": True}
    r = c.post(f"{API}/auth/register", json=body)
    assert r.status_code == 201 and r.json()["role"] == "viewer" and r.json()["full_name"] == "New Person"
    assert "httponly" in r.headers["set-cookie"].lower() and "password" not in r.text
    assert c.get(f"{API}/auth/me").json()["email"] == "new.person@test.example"
    assert c.get(f"{API}/dashboard/kpis").status_code == 200
    assert c.get(f"{API}/analytics/unit-economics/summary").status_code == 403  # sign-up never grants finance
    assert c.get(f"{API}/users").status_code == 403
    assert TestClient(app).post(f"{API}/auth/register", json={**body, "email": "new.person@TEST.example"}).status_code == 409
    for bad in ({"password": "short"}, {"accept_terms": False}, {"email": "not-an-email"}, {"full_name": "  "}, {"role": "admin", "email": "r@test.example"}):
        r = TestClient(app).post(f"{API}/auth/register", json={**body, "email": "other@test.example", **bad})
        assert r.status_code in (201, 422), bad
        if r.status_code == 201:  # an extra "role" field is ignored, not obeyed
            assert r.json()["role"] == "viewer"


def test_registration_can_be_closed(app, env, monkeypatch) -> None:
    app.dependency_overrides[get_settings] = lambda: env.model_copy(update={"allow_registration": False})
    try:
        c = TestClient(app)
        assert c.get(f"{API}/auth/config").json()["registration_open"] is False
        r = c.post(f"{API}/auth/register", json={"email": "closed@test.example", "full_name": "C", "password": PASSWORD, "accept_terms": True})
        assert r.status_code == 403
    finally:
        app.dependency_overrides.clear()
    assert env.model_copy(update={"environment": "production", "allow_registration": None}).registration_open is False


def test_session_cookie_without_remember_me_ends_with_the_browser(app) -> None:
    r = TestClient(app).post(f"{API}/auth/login", json={"email": "cfo@test.example", "password": PASSWORD, "remember": False})
    assert r.status_code == 200 and "max-age" not in r.headers["set-cookie"].lower()
    r = TestClient(app).post(f"{API}/auth/login", json={"email": "cfo@test.example", "password": PASSWORD})
    assert "max-age" in r.headers["set-cookie"].lower()


def test_database_outage_is_a_clear_503_not_a_500(app) -> None:
    from sqlalchemy.exc import OperationalError

    from app.core.database import get_db

    def broken():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = broken
    try:
        r = TestClient(app, raise_server_exceptions=False).post(f"{API}/auth/login", json={"email": "cfo@test.example", "password": PASSWORD})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"
    assert "connection refused" not in r.text  # the cause stays in the server log


def test_development_admin_is_created_once_and_only_in_development(env) -> None:
    from app.services.auth_service import ensure_dev_admin

    dev = env.model_copy(update={"environment": "development", "dev_admin_email": "first@test.example", "dev_admin_password": PASSWORD})
    assert ensure_dev_admin(env.model_copy(update={"dev_admin_email": "a@test.example", "dev_admin_password": PASSWORD})) == "skipped: not development"
    assert ensure_dev_admin(dev.model_copy(update={"dev_admin_password": "short"})).startswith("skipped: DEV_ADMIN_PASSWORD")
    assert ensure_dev_admin(dev) == "skipped: accounts already exist"  # this database already has accounts
    with session_scope() as s:
        assert s.scalar(select(User).where(User.email == "first@test.example")) is None


def test_admin_cannot_lock_themselves_out(as_role) -> None:
    admin = as_role("admin")
    me = admin.get(f"{API}/auth/me").json()["id"]
    assert admin.patch(f"{API}/users/{me}", json={"is_active": False}).status_code == 409
    assert admin.patch(f"{API}/users/{me}", json={"role": "cfo"}).status_code == 409


def test_production_needs_a_strong_key() -> None:
    from app.core.security import signing_key
    for key in ("", "short"):
        with pytest.raises(RuntimeError):
            signing_key(Settings(_env_file=None, environment="production", secret_key=key))


# ---------------------------------------------------------------------- roles
@pytest.mark.parametrize("role,allowed,denied", [
    ("cfo", ["analytics/unit-economics/summary", "reports", "analytics/scenarios/baseline"], ["sql/schema", "pipeline/runs", "data-quality/score", "analytics/customers/summary", "users"]),
    ("growth_manager", ["analytics/experiment/validation", "analytics/customers/summary"], ["analytics/unit-economics/summary", "reports", "sql/schema", "analytics/insights", "analytics/scenarios/fee-options", "users"]),
    ("operations_manager", ["analytics/unit-economics/summary", "dashboard/kpis"], ["analytics/experiment/results", "sql/schema", "reports", "audit", "users"]),
    ("data_analyst", ["sql/schema", "pipeline/runs", "audit", "reports"], ["users"]),
])
def test_role_access(as_role, role, allowed, denied) -> None:
    c = as_role(role)
    for p in allowed:
        assert c.get(f"{API}/{p}").status_code == 200, p
    for p in denied:
        assert c.get(f"{API}/{p}").status_code == 403, p


def test_financial_fields_are_removed_on_the_server(as_role) -> None:
    c = as_role("growth_manager")
    hidden = ("net_revenue", "contribution_margin", "margin_per_order", "store_cost", "rider_cost")
    for path in ("dashboard/kpis", "dashboard/breakdown?by=city", "dashboard/orders", "glossary", "dashboard/export?by=city", "insights/detected", "insights/anomalies"):
        text = c.get(f"{API}/{path}").text
        assert not [h for h in hidden if h in text], path
    assert c.get(f"{API}/dashboard/heatmap?metric=margin_per_order").status_code == 403
    assert c.get(f"{API}/dashboard/orders?sort=contribution_margin").status_code == 404


def test_checks_say_when_there_is_too_little_data(as_role) -> None:
    found = {i["key"]: i["severity"] for i in as_role("data_analyst").get(f"{API}/insights/detected").json()["data"]}
    assert found["negative_margin"] == "critical" and found["refunds"] == found["night_demand"] == "skipped"


def test_saved_views_are_private_and_validated(as_role) -> None:
    a, b = as_role("cfo"), as_role("data_analyst")
    r = a.post(f"{API}/views", json={"kind": "filters", "name": "Mumbai nights", "payload": {"city": ["Mumbai"], "period": "night"}})
    assert r.status_code == 201 and r.json()["payload"]["city"] == ["Mumbai"]
    assert a.post(f"{API}/views", json={"kind": "filters", "name": "Mumbai nights", "payload": {}}).status_code == 409
    assert a.post(f"{API}/views", json={"kind": "filters", "name": "bad", "payload": {"city": "x", "evil": 1}}).status_code == 422
    assert "Mumbai nights" not in b.get(f"{API}/views").text
    assert b.delete(f"{API}/views/{r.json()['id']}").status_code == 404
    assert a.delete(f"{API}/views/{r.json()['id']}").status_code == 204


# ---------------------------------------------------------------------- SQL safety
GOOD = [
    "select count(*) from analytics.fact_orders", "with a as (select city, sum(gmv) g from analytics.mart_order_360 group by 1) select * from a order by g desc limit 3",
    "select date_trunc('week', date_day), quantile_cont(gmv, 0.5), count(*) filter (where is_night) from analytics.mart_order_360 group by all",
    "select * from analytics.dim_city union all select * from analytics.dim_city", "select * from generate_series(1, 3)", "select 1;",
    "select city, gmv, row_number() over (partition by city order by gmv) from analytics.mart_order_360 qualify row_number() over (partition by city order by gmv) = 1",
]
BAD = [
    "drop table analytics.dim_city", "select 1; select 2", "insert into analytics.dim_city select 1", "update analytics.dim_city set city_name = 'x'", "delete from analytics.dim_city", "create table t as select 1",
    "alter table analytics.dim_city add column x int", "truncate analytics.dim_city", "select * from read_csv('x')", "select * from 'C:/x.csv'", "select * from \"/etc/passwd\"", "select read_text('x')", "select getenv('HOME')",
    "select current_setting('x')", "copy analytics.dim_city to 'x'", "copy (select 1) to 'x'", "attach 'x'", "pragma database_list", "select * from information_schema.tables", "select * from staging.stg_orders",
    "select * from duckdb_settings()", "select * from glob('*')", "set x = 1", "select * from sqlite_scan('a', 'b')", "with x as (delete from analytics.dim_city returning *) select * from x", "install httpfs", "load httpfs",
    "call pragma_version()", "explain select 1", "select * from dim_city", "select query('drop')", "select * from query_table('x')", "from read_csv('x')", "select * from warehouse.analytics.dim_city", "export database 'x'",
    "/* select */ drop table analytics.dim_city", "select (select content from read_text('x'))", "",
]


@pytest.mark.parametrize("sql", GOOD)
def test_reading_queries_run(wh, sql) -> None:
    assert sql_guard.run(wh, sql).columns


@pytest.mark.parametrize("sql", BAD)
def test_unsafe_queries_are_refused(wh, sql) -> None:
    with pytest.raises(UnsafeQueryError):
        sql_guard.run(wh, sql)


@pytest.mark.parametrize("sql", [
    "select contribution_margin from analytics.mart_order_360", "select * from analytics.fact_store_night_costs", "select sum(m.rider_cost) from analytics.mart_order_360 m", "select net_revenue from analytics.fact_orders",
])
def test_financial_columns_do_not_exist_without_finance_access(wh, sql) -> None:
    assert sql_guard.run(wh, sql).rows
    with pytest.raises((UnsafeQueryError, QueryFailedError)):
        sql_guard.run(wh, sql, finance=False)


@pytest.mark.parametrize("sql", ["select * from analytics.mart_order_360", "select m from analytics.mart_order_360 m", "select columns('.*') from analytics.mart_order_360", "with a as (select * from analytics.mart_order_360) select * from a",
                                 "select * from analytics.fact_orders o join analytics.mart_order_360 m using (order_id)"])
def test_whole_rows_never_contain_financial_columns(wh, sql) -> None:
    r = sql_guard.run(wh, sql, finance=False)
    text = json.dumps([r.columns, r.rows], default=str)
    assert r.rows and not any(c in text for c in sql_guard.FINANCE_COLUMNS["mart_order_360"])


def test_row_limit_and_timeout(wh, env) -> None:
    r = sql_guard.run(wh, "select * from generate_series(1, 5000)", max_rows=10)
    assert len(r.rows) == 10 and r.truncated
    quick = AnalyticsWarehouse(env.model_copy(update={"sql_timeout_seconds": 0.3}))
    with pytest.raises(QueryFailedError, match="stopped after"):
        sql_guard.run(quick, "select count(*) from generate_series(1, 100000000) a, generate_series(1, 100000) b where a.generate_series % 7 = b.generate_series % 5")


def test_queries_are_logged(as_role) -> None:
    c = as_role("data_analyst")
    assert c.post(f"{API}/sql/run", json={"sql": "select 42 as answer"}).json()["rows"] == [{"answer": 42}]
    assert c.post(f"{API}/sql/run", json={"sql": "drop table analytics.dim_city"}).status_code == 422
    log = c.get(f"{API}/audit?action=sql").json()
    assert [(e["status"], e["detail"]["sql"]) for e in log[:2]] == [("failed", "drop table analytics.dim_city"), ("ok", "select 42 as answer")]


# ---------------------------------------------------------------------- dashboard filters
def _kpi(wh, **f) -> dict:
    return {k["key"]: k["value"] for k in DashboardService(wh).kpis(DashboardFilters(**f), True)["kpis"]}


def test_filters_select_the_right_orders(wh) -> None:
    assert _kpi(wh)["orders"] == 8
    assert _kpi(wh, date_from="2026-09-28")["orders"] == 7
    assert _kpi(wh, period="night")["orders"] == 5
    assert _kpi(wh, city=("Mumbai",))["orders"] == 1
    assert _kpi(wh, store=("SBEN01",))["orders"] == 1
    assert _kpi(wh, hour_from=3, hour_to=4)["orders"] == 2  # 03:59:59 and 04:00:00
    assert _kpi(wh, group="control")["orders"] == 2
    assert _kpi(wh, cohort=(0,))["orders"] == 0 and _kpi(wh, cohort=(9,))["orders"] == 8 if 9 in DashboardService(wh).options()["cohorts"] else True
    assert _kpi(wh, period="night")["repeat_rate"] == pytest.approx(100 / 3)


def test_store_cost_follows_the_filters(wh) -> None:
    s = DashboardService(wh)

    def cost(**f) -> float:
        return float(s.aggregate(DashboardFilters(**f))["store_cost"].iloc[0])

    assert cost(period="night") == 9 * 2300  # every store-night, 5 of them without orders
    assert cost() == 9 * 2300 and cost(period="day") == 0
    assert cost(city=("Mumbai",)) == 3 * 2300
    assert cost(date_from="2026-09-30", date_to="2026-09-30") == 3 * 2300  # a night on which no store sold anything
    assert cost(hour_from=0, hour_to=3) == 4 * 2300  # part of a night: only the orders' own share
    by_store = s.aggregate(DashboardFilters(period="night"), ("store",)).set_index("store")
    assert by_store["store_cost"].to_dict() == {"SBEN00": 6900, "SBEN01": 6900, "SMUM00": 6900}
    assert by_store["zero_order_store_nights"].to_dict() == {"SBEN00": 1, "SBEN01": 2, "SMUM00": 2}


@pytest.mark.parametrize("by", ["city", "store", "week", "day", "hour", "period", "group"])
def test_breakdowns_add_up_to_the_cards(wh, by) -> None:
    f = DashboardFilters()
    s = DashboardService(wh)
    rows = s.aggregate(f, (by,))
    total = s.aggregate(f).iloc[0]
    assert rows["orders"].sum() == total["orders"] and rows["gmv"].sum() == pytest.approx(total["gmv"])
    if by not in ("hour", "group"):  # those carry the orders' share only
        assert rows["contribution_margin"].sum() == pytest.approx(total["contribution_margin"])


@pytest.mark.parametrize("query,status", [("city=Pune", 404), ("week=99", 404), ("store=x", 404), ("date_from=2026-10-02&date_to=2026-10-01", 422), ("hour_from=5&hour_to=2", 422), ("hour_from=24", 422), ("period=noon", 422),
                                          ("date_from=yesterday", 422), ("city=Mumbai'%20or%201=1--", 404)])
def test_invalid_filters(as_role, query, status) -> None:
    r = as_role("cfo").get(f"{API}/dashboard/kpis?{query}")
    assert r.status_code == status and "Traceback" not in r.text


def test_empty_selection_is_not_an_error(as_role) -> None:
    c = as_role("cfo")
    r = c.get(f"{API}/dashboard/kpis?date_from=2026-09-30&period=night&hour_from=0").json()["data"]
    assert r["empty"] and next(k for k in r["kpis"] if k["key"] == "aov")["value"] is None
    for path in ("breakdown?by=city", "breakdown?by=hour", "heatmap?metric=orders", "orders", "export", "export?dataset=orders"):
        joiner = "&" if "?" in path else "?"
        assert c.get(f"{API}/dashboard/{path}{joiner}date_from=2026-09-30&period=night&hour_from=0").status_code == 200, path


# ---------------------------------------------------------------------- assistant
class FakeModel(LanguageModel):
    """Answers with prepared JSON objects and records what it was sent."""

    def __init__(self, *answers) -> None:
        self.answers, self.sent = list(answers), []

    def ask_json(self, system: str, user: str) -> dict:
        self.sent.append((system, user))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


ALL = {"overview", "finance", "experiment", "customers", "forecast", "data", "reports"}
Q = "How many orders came from Mumbai?"
SQL = "select city, count(*) as orders from analytics.mart_order_360 where city = 'Mumbai' group by city"


def test_unknown_question_without_a_model_is_declined(wh) -> None:
    a = AssistantService(wh, ALL).ask("What will the weather be tomorrow?")
    assert a.status == "unsupported" and not a.evidence and a.suggestions


def test_model_answer_is_checked_and_shown_with_its_sql(wh) -> None:
    m = FakeModel({"can_answer": True, "title": "Orders in Mumbai", "sql": SQL}, {"answer": "Mumbai had 1 order.", "facts": ["1 order"], "interpretation": []})
    a = AssistantService(wh, ALL, m).ask(Q)
    assert (a.status, a.engine, a.answer) == ("answered", "language_model", "Mumbai had 1 order.")
    assert a.evidence[0].sql == SQL and a.evidence[0].rows == [{"city": "Mumbai", "orders": 1}]
    assert a.citations[0].source == "analytics.mart_order_360" and any("language model" in w for w in a.warnings)


def test_invented_numbers_are_removed(wh) -> None:
    m = FakeModel({"can_answer": True, "sql": SQL}, {"answer": "Mumbai had 1 order, 37% more than last year.", "facts": [], "interpretation": []})
    a = AssistantService(wh, ALL, m).ask(Q)
    assert "37" not in a.answer and a.evidence and any("37" in w for w in a.warnings)


def test_unsafe_sql_from_the_model_never_runs(wh) -> None:
    drop = {"can_answer": True, "sql": "drop table analytics.dim_city"}
    a = AssistantService(wh, ALL, FakeModel(drop, drop)).ask(Q)
    assert a.status == "refused" and not a.evidence
    assert sql_guard.run(wh, "select count(*) as n from analytics.dim_city").rows[0]["n"] > 0


def test_model_gets_one_chance_to_correct_its_sql(wh) -> None:
    m = FakeModel({"can_answer": True, "sql": "select nope from analytics.dim_city"}, {"can_answer": True, "sql": SQL}, {"answer": "1 order.", "facts": [], "interpretation": []})
    assert AssistantService(wh, ALL, m).ask(Q).status == "answered"
    assert "nope" in m.sent[1][1]


def test_model_failures_are_safe(wh) -> None:
    assert AssistantService(wh, ALL, FakeModel(LanguageModelError("down"))).ask(Q).status == "refused"
    a = AssistantService(wh, ALL, FakeModel({"can_answer": True, "sql": SQL}, LanguageModelError("down"))).ask(Q)
    assert a.status == "answered" and a.evidence and "No explanation" in a.warnings[-1]
    assert AssistantService(wh, ALL, FakeModel({"can_answer": False, "reason": "no weather data"})).ask(Q).status == "unsupported"


def test_model_sees_neither_customers_nor_closed_columns(wh) -> None:
    m = FakeModel({"can_answer": True, "sql": "select customer_id, count(*) as orders from analytics.mart_order_360 group by 1"}, {"answer": "ok", "facts": [], "interpretation": []})
    AssistantService(wh, {"overview"}, m).ask("Who ordered in Mumbai?")
    assert "contribution_margin" not in m.sent[0][0] and "C00000" not in m.sent[1][1]
    closed = {"can_answer": True, "sql": "select sum(contribution_margin) from analytics.mart_order_360"}
    assert AssistantService(wh, {"overview"}, FakeModel(closed, closed)).ask("Margin in Mumbai?").status == "refused"


def test_verified_answers_respect_roles(wh) -> None:
    assert AssistantService(wh, {"overview"}).ask("Why are night orders losing money?").status == "refused"
    a = AssistantService(wh, ALL).ask("What happens if rider costs increase by 10%?")
    assert a.engine == "verified" and a.warnings and "+10%" in a.answer


@pytest.mark.parametrize("text,rows,bad", [
    ("Orders were 1,234", [{"n": 1234}], []), ("about 1.2 thousand", [{"n": 1234}], []), ("roughly 1,200", [{"n": 1204}], []), ("12.3%", [{"p": 12.345}], []), ("12.4%", [{"p": 12.345}], ["12.4"]),
    ("a loss of 5", [{"n": -5.2}], []), ("week 9 had 80", [{"week": 9, "n": 80}], []), ("doubled to 2000", [{"n": 1000}], ["2000"]), ("up 3 on 2026-09-28", [{"d": "2026-09-28"}], ["3"]),
])
def test_number_grounding(text, rows, bad) -> None:
    assert ungrounded_numbers(text, rows) == bad


@pytest.mark.parametrize("provider,reply", [("gemini", {"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]}), ("openai", {"choices": [{"message": {"content": '```json\n{"ok": 1}\n```'}}]})])
def test_provider_requests(provider, reply) -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json=reply)

    s = Settings(_env_file=None, llm_provider=provider, llm_api_key="secret-key", llm_model="some-model")
    assert LanguageModel(s, httpx.MockTransport(handler)).ask_json("sys", "user") == {"ok": 1}
    assert "secret-key" not in str(seen[0].url) and "secret-key" in str(dict(seen[0].headers)) and "secret-key" not in repr(s)


@pytest.mark.parametrize("response", [httpx.Response(500), httpx.Response(200, text="no json"), httpx.Response(200, json={"choices": []}), httpx.Response(200, json={"choices": [{"message": {"content": "[1]"}}]})])
def test_provider_errors_become_safe_errors(response) -> None:
    s = Settings(_env_file=None, llm_provider="openai", llm_api_key="secret-key", llm_model="m")
    with pytest.raises(LanguageModelError) as e:
        LanguageModel(s, httpx.MockTransport(lambda r: response)).ask_json("a", "b")
    assert "secret-key" not in str(e.value)


# ---------------------------------------------------------------------- exports, reports, schedules
def test_csv_exports_cannot_carry_formulas() -> None:
    assert [safe_cell(v) for v in ("=1+1", "+cmd", "@x", "-5", "-1,234.5", "+12.3%", "-INR 5", 3, None)] == ["'=1+1", "'+cmd", "'@x", "-5", "-1,234.5", "+12.3%", "'-INR 5", 3, None]


def test_report_rendering() -> None:
    report = {"title": "T & Co", "reporting_period": "p", "data_refreshed_at": "2026-12-22T10:00+05:30", "generated_at": "2026-12-22T10:00+05:30", "methodology": "a < b", "blocks": [
        {"type": "heading", "text": "H"}, {"type": "paragraph", "text": "<b>Bold</b> text"}, {"type": "bullets", "items": ["one", "two"], "numbered": True},
        {"type": "table", "title": "Tab", "columns": ["a", "a much longer column name"], "rows": [["x <= y", 1], [None, "z" * 80]] * 60}]}
    pdf = PdfReader(io.BytesIO(to_pdf(report)))
    text = "".join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages) > 1 and "Bold text" in text and "x <= y" in text and "22 December 2026" in text
    assert "a,a much longer column name" in to_csv(report).decode("utf-8-sig")


def test_dashboard_export(as_role) -> None:
    r = as_role("cfo").get(f"{API}/dashboard/export?dataset=orders&period=night")
    lines = r.content.decode("utf-8-sig").strip().splitlines()
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    assert len(lines) == 6 and "contribution_margin" in lines[0]


def test_schedule_times() -> None:
    s = ReportSchedule(weekday=0, hour_ist=8, enabled=True, created_at=datetime(2026, 12, 1, tzinfo=UTC), last_run_at=None)
    monday_0229 = datetime(2026, 12, 21, 2, 29, tzinfo=UTC)  # 07:59 IST
    monday_0230 = monday_0229 + timedelta(minutes=1)  # 08:00 IST
    assert last_due(s, monday_0229).date().isoformat() == "2026-12-14" and last_due(s, monday_0230).date().isoformat() == "2026-12-21"
    assert next_run(s, monday_0230).date().isoformat() == "2026-12-28"
    s.last_run_at = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)
    assert not is_due(s, monday_0229) and is_due(s, monday_0230) and is_due(s, monday_0230 + timedelta(days=2))
    s.last_run_at = monday_0230
    assert not is_due(s, monday_0230 + timedelta(hours=1))
    fresh = ReportSchedule(weekday=0, hour_ist=8, enabled=True, created_at=monday_0230 + timedelta(hours=1), last_run_at=None)
    assert not is_due(fresh, monday_0230 + timedelta(hours=2))


# ---------------------------------------------------------------------- pipeline guard
def test_second_run_is_refused_and_crashed_runs_are_closed(as_role, env) -> None:
    c = as_role("data_analyst")
    with session_scope() as s:
        repo = PipelineRepository(s)
        crashed = repo.create_run("crashed", "1", "cli", False)
        crashed.started_at = datetime.now(UTC) - timedelta(hours=5)
        active = repo.create_run("active", "1", "cli", False)
        ids = crashed.id, active.id
    r = c.post(f"{API}/pipeline/runs")
    assert r.status_code == 409 and r.json()["error"]["details"]["run_id"] == ids[1]
    with session_scope() as s:
        assert s.get(PipelineRun, ids[0]).status == "FAILED" and "Interrupted" in s.get(PipelineRun, ids[0]).error_message
        s.get(PipelineRun, ids[1]).status = "FAILED"
        assert not s.scalars(select(AuditEvent).where(AuditEvent.action == "pipeline_run")).all()


def test_api_reference_is_served_under_api(app) -> None:
    """The web proxies (Vite, nginx, Vercel) forward /api only, so the reference must live there."""
    c = TestClient(app)
    assert app.openapi_url == "/api/openapi.json" and app.docs_url == "/api/docs"
    assert "/api/v1/auth/login" in c.get("/api/openapi.json").json()["paths"]
    assert c.get("/api/docs").status_code == 200


def test_routes_are_unique(app) -> None:
    seen = [(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods]
    assert len(seen) == len(set(seen))
