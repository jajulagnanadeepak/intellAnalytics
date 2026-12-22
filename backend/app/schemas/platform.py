"""Request and response models for accounts, dashboard filters, SQL, assistant, reports and saved work."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.security import MIN_PASSWORD_LENGTH
from app.schemas.analytics import ScenarioInputs
from app.schemas.data_quality import UtcDateTime

RoleName = Literal["cfo", "growth_manager", "operations_manager", "data_analyst", "admin", "viewer"]
Password = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


# ---------------------------------------------------------------------- accounts
class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    remember: bool = Field(default=True, description="False: the browser forgets the session when it closes")


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Password
    accept_terms: bool

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Enter your name")
        return v.strip()

    @field_validator("accept_terms")
    @classmethod
    def _terms(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Accept the terms to create an account")
        return v


class AuthConfigOut(BaseModel):
    """What the sign-in pages may offer. Public, so it holds no secrets."""

    registration_open: bool
    min_password_length: int
    session_hours: int
    password_reset: Literal["administrator"] = "administrator"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str
    role_label: str
    areas: list[str]
    is_active: bool
    last_login_at: UtcDateTime | None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Password


class UserCreate(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    full_name: str = Field(min_length=1, max_length=120)
    role: RoleName
    password: str = Password


class UserUpdate(BaseModel):
    role: RoleName | None = None
    is_active: bool | None = None


# ---------------------------------------------------------------------- dashboard
class DashboardFilters(BaseModel):
    """Filters shared by every dashboard endpoint. Empty means no restriction. Hashable, so results can be cached."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    city: tuple[str, ...] = ()
    store: tuple[str, ...] = ()
    date_from: date | None = None
    date_to: date | None = None
    week: tuple[int, ...] = ()
    period: Literal["night", "day"] | None = None
    hour_from: int | None = Field(None, ge=0, le=23)
    hour_to: int | None = Field(None, ge=0, le=23)
    group: Literal["free_delivery", "control"] | None = None
    cohort: tuple[int, ...] = Field((), description="Study week of the first night order; 0 = never ordered at night")

    @field_validator("city", "store", "week", "cohort")
    @classmethod
    def _limited(cls, v: tuple) -> tuple:
        if len(v) > 40:
            raise ValueError("too many values")
        return tuple(sorted(set(v)))

    @model_validator(mode="after")
    def _ordered(self) -> DashboardFilters:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        if self.hour_from is not None and self.hour_to is not None and self.hour_from > self.hour_to:
            raise ValueError("hour_from must not be after hour_to")
        return self


# ---------------------------------------------------------------------- SQL and assistant
class SqlRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=10_000)


class SqlResponse(BaseModel):
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool
    duration_ms: float


class AssistantQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class SqlEvidence(BaseModel):
    title: str
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool = False


class Citation(BaseModel):
    metric: str
    definition: str
    source: str


class AssistantAnswer(BaseModel):
    status: Literal["answered", "unsupported", "refused"]
    engine: Literal["verified", "language_model", "none"]
    answer: str
    facts: list[str] = []
    interpretation: list[str] = []
    calculation: list[str] = []
    evidence: list[SqlEvidence] = []
    citations: list[Citation] = []
    warnings: list[str] = []
    suggestions: list[str] = []


# ---------------------------------------------------------------------- scenarios, saved work, schedules
class NamedScenario(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    inputs: ScenarioInputs


class ScenarioComparison(BaseModel):
    scenarios: list[NamedScenario] = Field(min_length=1, max_length=6)


class SavedViewIn(BaseModel):
    kind: Literal["filters", "scenario"]
    name: str = Field(min_length=1, max_length=80)
    payload: dict[str, Any]

    @model_validator(mode="after")
    def _valid_payload(self) -> SavedViewIn:
        """Store only payloads the application can load again."""
        model = DashboardFilters if self.kind == "filters" else ScenarioInputs
        self.payload = model.model_validate(self.payload).model_dump(mode="json", exclude_none=True)
        return self


class SavedViewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    name: str
    payload: dict[str, Any]
    created_at: UtcDateTime


ReportKey = Literal["answers", "data-quality", "unit-economics", "experiment", "forecast", "cfo-memo"]


class ScheduleIn(BaseModel):
    report_key: ReportKey
    file_format: Literal["pdf", "csv"] = "pdf"
    weekday: int = Field(ge=0, le=6, description="0 = Monday")
    hour_ist: int = Field(ge=0, le=23)
    enabled: bool = True


class ScheduleOut(ScheduleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    last_run_at: UtcDateTime | None
    last_file: str | None
    next_run_at: UtcDateTime | None = None


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: UtcDateTime
    user_email: str | None
    action: str
    status: str
    duration_ms: float | None
    detail: dict[str, Any]
