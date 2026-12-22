"""Data-quality dashboard endpoints. All numbers come from the latest successful pipeline run."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_dq_service, require
from app.schemas.data_quality import CountsResponse, InventoryResponse, IssuesResponse, MetricResponse, ScoreResponse
from app.services.data_quality_service import DataQualityService

router = APIRouter(prefix="/data-quality", tags=["data-quality"], dependencies=[Depends(require("data"))])


@router.get("/inventory", response_model=InventoryResponse, summary="Dataset inventory with file metadata and discovered schemas")
def inventory(svc: DataQualityService = Depends(get_dq_service)):
    return svc.inventory()


@router.get("/raw-counts", response_model=CountsResponse, summary="Row counts per raw source file")
def raw_counts(svc: DataQualityService = Depends(get_dq_service)):
    return svc.raw_counts()


@router.get("/cleaned-counts", response_model=CountsResponse, summary="Cleaned / star-schema row counts and raw-to-clean reconciliation")
def cleaned_counts(svc: DataQualityService = Depends(get_dq_service)):
    return svc.cleaned_counts()


@router.get("/duplicates", response_model=MetricResponse, summary="Duplicate order detection results")
def duplicates(svc: DataQualityService = Depends(get_dq_service)):
    return svc.metric_view("duplicates", "duplicate_orders")


@router.get("/city-normalization", response_model=MetricResponse, summary="City spelling to canonical city mapping")
def city_normalization(svc: DataQualityService = Depends(get_dq_service)):
    return svc.metric_view("city_normalization", "city_spellings")


@router.get("/timezone", response_model=MetricResponse, summary="UTC vs IST detection and correction statistics")
def timezone(svc: DataQualityService = Depends(get_dq_service)):
    return svc.metric_view("timezone", "mixed_timezones")


@router.get("/test-orders", response_model=MetricResponse, summary="Test-order removal statistics")
def test_orders(svc: DataQualityService = Depends(get_dq_service)):
    return svc.metric_view("test_orders", "test_orders")


@router.get("/refunds", response_model=MetricResponse, summary="Refund linkage and double-count validation")
def refunds(svc: DataQualityService = Depends(get_dq_service)):
    return svc.refunds()


@router.get("/missing-values", response_model=MetricResponse, summary="Missing values: structural vs defective")
def missing_values(svc: DataQualityService = Depends(get_dq_service)):
    return svc.metric_view("missing_values", "missing_values")


@router.get("/issues", response_model=IssuesResponse, summary="All ten investigated data-quality issues")
def issues(svc: DataQualityService = Depends(get_dq_service)):
    return svc.issues()


@router.get("/issues/{issue_key}", response_model=IssuesResponse, summary="One data-quality issue by key")
def issue(issue_key: str, svc: DataQualityService = Depends(get_dq_service)):
    return svc.issue(issue_key)


@router.get("/score", response_model=ScoreResponse, summary="Data-quality score, raw vs cleaned")
def score(svc: DataQualityService = Depends(get_dq_service)):
    return svc.score()
