"""Source data contracts.

These contracts were written *after* inspecting every source file of the
Night Owl v1.1 dataset (see docs/DATA_DICTIONARY.md). They describe what the
ingestion layer expects; deviations are recorded as schema drift or
type-validation errors rather than silently accepted.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ColumnType = Literal["id", "string", "int", "float", "bool", "date", "timestamp", "enum"]


@dataclass(frozen=True)
class ColumnContract:
    """Expected properties of one source column."""

    name: str
    type: ColumnType
    nullable: bool = False
    pattern: str | None = None  # regex for ids / timestamps
    allowed: tuple[str, ...] | None = None  # enum values
    description: str = ""


@dataclass(frozen=True)
class DatasetContract:
    """Expected schema of one source file."""

    name: str
    file_name: str
    file_format: Literal["csv", "json"]
    primary_key: tuple[str, ...]
    columns: tuple[ColumnContract, ...]
    description: str = ""
    relationships: dict[str, str] = field(default_factory=dict)  # column -> "dataset.column"

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


# Timestamps arrive in two textual formats: "YYYY-MM-DD HH:MM:SS" (app, IST, naive)
# and "YYYY-MM-DDTHH:MM:SSZ" (legacy_pos, UTC). Both are accepted at ingestion.
TS_PATTERN = r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}Z?$"

ORDERS = DatasetContract(
    name="orders",
    file_name="orders.csv",
    file_format="csv",
    primary_key=("order_id",),
    description="Raw order events. Refunds are separate negative rows (status REFUNDED, order_id suffix '-R').",
    relationships={
        "customer_id": "customers.customer_id",
        "store_id": "stores.store_id",
        "rider_id": "riders.rider_id",
    },
    columns=(
        ColumnContract("order_id", "id", pattern=r"^[OT]\d{7}(-R)?$", description="Order id; '-R' suffix = refund row; 'T' prefix = test order"),
        ColumnContract("customer_id", "id", pattern=r"^C(\d{6}|_TEST_QA)$"),
        ColumnContract("store_id", "id", pattern=r"^S[A-Z]{3}\d{2}$"),
        ColumnContract("rider_id", "id", pattern=r"^R[A-Z]{3}\d{3}$"),
        ColumnContract("city", "string", description="Free-text city; several spellings per city"),
        ColumnContract("created_at", "timestamp", pattern=TS_PATTERN, description="Order time, IST (app) or UTC (legacy_pos)"),
        ColumnContract("source_system", "enum", allowed=("app", "legacy_pos")),
        ColumnContract("status", "enum", allowed=("DELIVERED", "CANCELLED", "REFUNDED")),
        ColumnContract("gmv", "float", description="Gross merchandise value INR; negative on refund rows"),
        ColumnContract("discount", "float"),
        ColumnContract("delivery_fee", "float"),
        ColumnContract("promo_code", "string", nullable=True),
        ColumnContract("promised_minutes", "int"),
        ColumnContract("delivered_minutes", "float", nullable=True, description="Empty for CANCELLED and REFUNDED rows"),
        ColumnContract("is_test", "bool"),
    ),
)

CUSTOMERS = DatasetContract(
    name="customers",
    file_name="customers.csv",
    file_format="csv",
    primary_key=("customer_id",),
    columns=(
        ColumnContract("customer_id", "id", pattern=r"^C\d{6}$"),
        ColumnContract("city", "string"),
        ColumnContract("signup_date", "date", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    ),
)

STORES = DatasetContract(
    name="stores",
    file_name="stores.csv",
    file_format="csv",
    primary_key=("store_id",),
    columns=(
        ColumnContract("store_id", "id", pattern=r"^S[A-Z]{3}\d{2}$"),
        ColumnContract("city", "string"),
        ColumnContract("night_enabled", "bool"),
    ),
)

RIDERS = DatasetContract(
    name="riders",
    file_name="riders.csv",
    file_format="csv",
    primary_key=("rider_id",),
    columns=(
        ColumnContract("rider_id", "id", pattern=r"^R[A-Z]{3}\d{3}$"),
        ColumnContract("city", "string"),
    ),
)

EXPERIMENT = DatasetContract(
    name="experiment_assignment",
    file_name="experiment_assignment.csv",
    file_format="csv",
    primary_key=("customer_id",),
    relationships={"customer_id": "customers.customer_id"},
    columns=(
        ColumnContract("customer_id", "id", pattern=r"^C\d{6}$"),
        ColumnContract("experiment_group", "enum", allowed=("free_delivery", "control")),
        ColumnContract("assigned_at", "date", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    ),
)

RIDER_COST = DatasetContract(
    name="cost_rider_by_hour",
    file_name="cost_rider_by_hour.csv",
    file_format="csv",
    primary_key=("hour",),
    columns=(
        ColumnContract("hour", "int"),
        ColumnContract("rider_cost_per_order", "float"),
    ),
)

COST_SHEET = DatasetContract(
    name="cost_sheet",
    file_name="cost_sheet.json",
    file_format="json",
    primary_key=(),
    columns=(
        ColumnContract("gross_margin_on_goods", "float"),
        ColumnContract("packaging_cost_per_order", "float"),
        ColumnContract("night_store_cost_per_store_per_night_inr", "float"),
        ColumnContract("notes", "string", nullable=True),
    ),
)

CONTRACTS: dict[str, DatasetContract] = {
    c.name: c for c in (ORDERS, CUSTOMERS, STORES, RIDERS, EXPERIMENT, RIDER_COST, COST_SHEET)
}

# Documentation files shipped inside the dataset zip; preserved in raw, not ingested as tables.
DOCUMENT_FILES = ("README.md", "questions.md")
