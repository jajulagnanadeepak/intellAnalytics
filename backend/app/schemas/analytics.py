"""Request and response models of the analytics API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AnalysisResponse(BaseModel):
    """Common envelope: what was analysed, and the result."""

    analysis: str
    data: dict[str, Any] | list[dict[str, Any]]


class ValidationCheck(BaseModel):
    check: str
    passed: bool
    detail: str


class QuestionAnswer(BaseModel):
    """One row of the central answer table."""

    id: int
    question: str
    metric_definition: str
    numerator: str
    denominator: str
    answer: str
    result: list[dict[str, Any]]
    calculation: str
    data_source: list[str]
    sql_file: str
    sql: str
    validation: list[ValidationCheck]
    interpretation: str


class AnswerTable(BaseModel):
    questions: list[QuestionAnswer]
    all_validated: bool


class ScenarioInputs(BaseModel):
    """Levers of the night-delivery simulator. Leave a field out to keep the observed value."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    city: str | None = Field(None, description="Limit to one city, for example 'Mumbai'")
    delivery_fee_subsidy_inr: float | None = Field(None, ge=0, le=25, description="Subsidy per order against the 25 INR night fee; 25 = free delivery for everyone")
    fee_response: Literal["none", "full_period", "late_period"] = Field(
        "none", description="How orders react to the subsidy: not at all, or by the lift the experiment measured")
    night_demand_change_pct: float = Field(0, ge=-100, le=1000)
    rider_cost_change_pct: float = Field(0, ge=-100, le=500)
    packaging_cost_change_pct: float = Field(0, ge=-100, le=500)
    store_cost_change_pct: float = Field(0, ge=-100, le=500)
    discount_rate_pct: float | None = Field(None, ge=0, le=100, description="Discount as % of GMV")
    repeat_rate_pct: float | None = Field(None, ge=0, le=100, description="% of night customers placing 2+ night orders")
