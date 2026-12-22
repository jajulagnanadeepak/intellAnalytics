"""Dashboard, detected insights, SQL explorer, assistant, scenario comparison, reports and freshness."""
from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.analytics import sql_guard
from app.analytics.glossary import glossary
from app.analytics.warehouse import AnalyticsWarehouse, clean_value
from app.api.deps import current_user, get_reporting, get_warehouse, has_finance, require
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import PermissionDeniedError, SchemaValidationError
from app.core.security import areas_of
from app.models import User
from app.repositories.pipeline_repository import PipelineRepository
from app.schemas.analytics import AnalysisResponse
from app.schemas.platform import AssistantAnswer, AssistantQuestion, DashboardFilters, ReportKey, ScenarioComparison, SqlRequest, SqlResponse
from app.services import audit_service
from app.services.analytics import BusinessInsightsService, DashboardService, InsightDetectionService, OrderAnalyticsService, ScenarioSimulationService
from app.services.analytics.dashboard import FINANCE_FIELDS
from app.services.analytics.insights import QUESTIONS
from app.services.assistant_service import AssistantService
from app.services.reporting_service import ReportingService, safe_cell, to_csv, to_pdf

router = APIRouter()
Dimension = Literal["city", "store", "week", "day", "hour", "period", "group"]
Metric = Literal["orders", "gmv", "aov", "on_time_pct", "refund_rate", "margin_per_order", "contribution_margin"]
EXPORT_LIMIT = 50_000


def _out(name: str, data: Any) -> dict[str, Any]:
    return {"analysis": name, "data": clean_value(data)}


def _csv(name: str, columns: list[str], rows: list[dict[str, Any]]) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    w.writerows([[safe_cell(r.get(c)) for c in columns] for r in rows])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


# ---------------------------------------------------------------------- dashboard
def filters(city: Annotated[list[str] | None, Query()] = None, store: Annotated[list[str] | None, Query()] = None, date_from: date | None = None, date_to: date | None = None,
            week: Annotated[list[int] | None, Query()] = None, period: Literal["night", "day"] | None = None, hour_from: Annotated[int | None, Query(ge=0, le=23)] = None,
            hour_to: Annotated[int | None, Query(ge=0, le=23)] = None, group: Literal["free_delivery", "control"] | None = None,
            cohort: Annotated[list[int] | None, Query()] = None) -> DashboardFilters:
    try:
        return DashboardFilters(city=tuple(city or ()), store=tuple(store or ()), date_from=date_from, date_to=date_to, week=tuple(week or ()), period=period,
                                hour_from=hour_from, hour_to=hour_to, group=group, cohort=tuple(cohort or ()))
    except ValidationError as exc:
        raise SchemaValidationError(exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc


Filters = Annotated[DashboardFilters, Depends(filters)]
Overview = Annotated[User, Depends(require("overview"))]
Warehouse = Annotated[AnalyticsWarehouse, Depends(get_warehouse)]


@router.get("/dashboard/options", response_model=AnalysisResponse, tags=["dashboard"], summary="Values available for each filter")
def options(_: Overview, w: Warehouse):
    return _out("filter_options", DashboardService(w).options())


@router.get("/dashboard/kpis", response_model=AnalysisResponse, tags=["dashboard"], summary="KPI cards for the selection, with the previous period")
def kpis(user: Overview, w: Warehouse, f: Filters):
    return _out("kpis", DashboardService(w).kpis(f, has_finance(user)))


@router.get("/dashboard/breakdown", response_model=AnalysisResponse, tags=["dashboard"], summary="All metrics split by one or two dimensions")
def breakdown(user: Overview, w: Warehouse, f: Filters, by: Annotated[list[Dimension], Query(min_length=1, max_length=2)]):
    s = DashboardService(w)
    return _out("breakdown", {"by": by, "cost_basis": s.cost_basis(f), "rows": s.breakdown(f, tuple(dict.fromkeys(by)), has_finance(user))})


@router.get("/dashboard/heatmap", response_model=AnalysisResponse, tags=["dashboard"], summary="One metric over two dimensions")
def heatmap(user: Overview, w: Warehouse, f: Filters, rows: Literal["city", "store"] = "city", columns: Literal["week", "hour"] = "week", metric: Metric = "orders"):
    if metric in FINANCE_FIELDS and not has_finance(user):
        raise PermissionDeniedError("Your role does not include financial data.")
    return _out("heatmap", DashboardService(w).heatmap(f, rows, columns, metric))


@router.get("/dashboard/orders", response_model=AnalysisResponse, tags=["dashboard"], summary="The orders behind a number")
def orders(user: Overview, w: Warehouse, f: Filters, limit: Annotated[int, Query(ge=1, le=200)] = 25, offset: Annotated[int, Query(ge=0)] = 0,
           sort: str = "created_at_ist", descending: bool = True):
    return _out("orders", DashboardService(w).orders(f, has_finance(user), limit, offset, sort, descending))


@router.get("/dashboard/export", tags=["dashboard"], summary="Download the selection as CSV", response_class=Response)
def export(user: Overview, w: Warehouse, f: Filters, dataset: Literal["orders", "breakdown"] = "breakdown", by: Annotated[list[Dimension] | None, Query(max_length=2)] = None):
    s, detail = DashboardService(w), {"dataset": dataset, "filters": f.model_dump(mode="json", exclude_defaults=True)}
    with audit_service.audited("export", user, detail):
        if dataset == "orders":
            data = s.orders(f, has_finance(user), EXPORT_LIMIT, 0, "created_at_ist", True)
            columns, rows = data["columns"], data["rows"]
            detail["truncated"] = data["total"] > EXPORT_LIMIT
        else:
            rows = s.breakdown(f, tuple(dict.fromkeys(by or ["city"])), has_finance(user))
            columns = list(rows[0]) if rows else ["no_data"]
        detail["rows"] = len(rows)
    response = _csv(f"zippto_{dataset}", columns, rows)
    if detail.get("truncated"):
        response.headers["X-Truncated-To"] = str(EXPORT_LIMIT)
    return response


# ---------------------------------------------------------------------- insights
@router.get("/insights/detected", response_model=AnalysisResponse, tags=["insights"], summary="Automated checks: problems found and checks passed")
def detected(user: Overview, w: Warehouse):
    allowed = areas_of(user.role)
    return _out("detected_insights", [i for i in InsightDetectionService(w).detect() if (not i["finance"] or "finance" in allowed) and (i["key"] != "experiment" or "experiment" in allowed)])


@router.get("/insights/anomalies", response_model=AnalysisResponse, tags=["insights"], summary="Unusual days in orders, refunds, delivery and cost")
def anomalies(user: Overview, w: Warehouse):
    data = InsightDetectionService(w).anomalies()
    if not has_finance(user):
        data["anomalies"] = [a for a in data["anomalies"] if not a["finance"]]
    return _out("anomalies", data)


@router.get("/glossary", response_model=AnalysisResponse, tags=["insights"], summary="Definitions and formulas of every KPI")
def metric_glossary(user: Annotated[User, Depends(current_user)]):
    return _out("glossary", glossary(has_finance(user)))


@router.get("/freshness", response_model=AnalysisResponse, tags=["insights"], summary="When each dataset and the metrics were last updated")
def freshness(_: Annotated[User, Depends(current_user)], w: Warehouse, db: Annotated[Session, Depends(get_db)]):
    run = PipelineRepository(db).latest_successful_run()
    period = w.one("select min(date_day) as first_date, max(date_day) as last_date from analytics.mart_order_360")
    return _out("freshness", {
        "metrics_built_at": datetime.fromtimestamp(w.path.stat().st_mtime, UTC), "data_from": period["first_date"], "data_to": period["last_date"],
        "last_successful_run": {"id": run.id, "finished_at": _utc(run.finished_at), "score": run.data_quality_score} if run else None,
        "datasets": [{"dataset": f.dataset, "rows": f.row_count, "checked_at": _utc(f.finished_at or f.ingested_at), "status": f.status} for f in sorted(run.files, key=lambda f: f.dataset)] if run else []})


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


# ---------------------------------------------------------------------- SQL explorer
@router.get("/sql/schema", response_model=AnalysisResponse, tags=["sql"], summary="Tables and columns open to queries")
def sql_schema(_: Annotated[User, Depends(require("data"))], w: Warehouse):
    return _out("schema", sql_guard.schema(w))


@router.get("/sql/examples", response_model=AnalysisResponse, tags=["sql"], summary="The 12 published business queries")
def sql_examples(_: Annotated[User, Depends(require("data"))], w: Warehouse):
    s = OrderAnalyticsService(w)
    return _out("examples", [{"id": i, "title": q.text, "sql": s.question_sql(i)} for i, q in QUESTIONS.items()])


@router.post("/sql/run", response_model=SqlResponse, tags=["sql"], summary="Run one read-only SELECT")
def sql_run(body: SqlRequest, user: Annotated[User, Depends(require("data"))], w: Warehouse):
    detail = {"sql": body.sql}
    with audit_service.audited("sql", user, detail):
        r = sql_guard.run(w, body.sql)
        detail["rows"] = len(r.rows)
    return {"sql": r.sql, "columns": r.columns, "rows": r.rows, "truncated": r.truncated, "duration_ms": r.duration_ms}


# ---------------------------------------------------------------------- assistant
@router.get("/assistant/status", response_model=AnalysisResponse, tags=["assistant"], summary="Which engines are available, and example questions")
def assistant_status(user: Annotated[User, Depends(require("assistant"))], w: Warehouse, settings: Annotated[Settings, Depends(get_settings)]):
    return _out("assistant_status", {"language_model": settings.llm_enabled, "provider": settings.llm_provider if settings.llm_enabled else None,
                                     "model": settings.llm_model if settings.llm_enabled else None, "suggestions": AssistantService(w, areas_of(user.role)).suggestions()})


@router.post("/assistant/ask", response_model=AssistantAnswer, tags=["assistant"], summary="Ask a question in plain language")
def assistant_ask(body: AssistantQuestion, user: Annotated[User, Depends(require("assistant"))], w: Warehouse):
    detail: dict[str, Any] = {"question": body.question}
    with audit_service.audited("assistant", user, detail):
        answer = AssistantService(w, areas_of(user.role)).ask(body.question)
        detail.update(engine=answer.engine, outcome=answer.status, sql=[e.sql for e in answer.evidence], warnings=answer.warnings)
    return clean_value(answer.model_dump())


# ---------------------------------------------------------------------- scenarios
@router.post("/scenarios/compare", response_model=AnalysisResponse, tags=["analytics"], summary="Compare up to six scenarios with the observed result")
def compare(body: ScenarioComparison, user: Annotated[User, Depends(require("finance"))], w: Warehouse):
    with audit_service.audited("scenario", user, {"scenarios": [s.model_dump(mode="json", exclude_defaults=True) for s in body.scenarios]}):
        sim = ScenarioSimulationService(w)
        return _out("scenario_comparison", [{"name": s.name, **sim.simulate(s.inputs)} for s in body.scenarios])


# ---------------------------------------------------------------------- reports
Reports = Annotated[User, Depends(require("reports"))]


@router.get("/reports", response_model=AnalysisResponse, tags=["reports"], summary="Available reports")
def reports(_: Reports, r: Annotated[ReportingService, Depends(get_reporting)]):
    return _out("reports", r.catalogue())


@router.get("/reports/executive-summary", response_model=AnalysisResponse, tags=["reports"], summary="Findings and recommendations from validated results")
def executive_summary(_: Reports, w: Warehouse):
    s = BusinessInsightsService(w).summary()
    return _out("executive_summary", {"findings": s["findings"], "recommendations": s["recommendations"]})


@router.get("/reports/{key}", response_model=AnalysisResponse, tags=["reports"], summary="Report content for the screen")
def report(key: ReportKey, _: Reports, r: Annotated[ReportingService, Depends(get_reporting)]):
    return _out("report", r.build(key))


@router.get("/reports/{key}/download", tags=["reports"], summary="Report as PDF or CSV", response_class=Response)
def download(key: ReportKey, user: Reports, r: Annotated[ReportingService, Depends(get_reporting)], format: Literal["pdf", "csv"] = "pdf"):
    with audit_service.audited("report", user, {"report": key, "format": format}):
        content = r.build(key)
        body = to_pdf(content) if format == "pdf" else to_csv(content)
    return Response(body, media_type="application/pdf" if format == "pdf" else "text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="zippto_{key}.{format}"'})
