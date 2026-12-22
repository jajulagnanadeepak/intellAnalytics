"""Data-quality bookkeeping: issue audit records, validation checks and the quality score."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class IssueResult:
    """Audit trail for one investigated data-quality issue (mirrors the ``dq_issues`` table)."""

    issue_key: str
    issue_number: int
    title: str
    dataset: str
    original_row_count: int
    affected_records: int
    detection_method: str
    cleaning_rule: str
    action: str  # removed | fixed | split | flagged | none
    records_fixed: int
    records_removed: int
    remaining_records: int
    validation_passed: bool
    validation_detail: str
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Check:
    """One named post-cleaning validation check."""

    name: str
    passed: bool
    observed: int | float | str
    expected: str

    def to_dict(self) -> dict:
        return asdict(self)


def quality_dimensions(
    total: int, duplicate_rows: int, invalid_rows: int, inconsistent_rows: int, missing_required_cells: int, required_cells: int
) -> dict[str, float]:
    """Return the four quality dimensions (0-1) and the overall score (0-100).

    * uniqueness   = 1 - duplicate rows / rows
    * validity     = 1 - rows breaking a validity rule (test, numeric, relationship, duration) / rows
    * consistency  = 1 - rows with a non-canonical city or a non-IST timestamp / rows
    * completeness = 1 - missing required cells / required cells (structural blanks excluded)
    The overall score is the unweighted mean of the four dimensions x 100.
    """
    if total == 0:
        return {"uniqueness": 1.0, "validity": 1.0, "consistency": 1.0, "completeness": 1.0, "score": 100.0}
    dims = {
        "uniqueness": 1 - duplicate_rows / total,
        "validity": 1 - invalid_rows / total,
        "consistency": 1 - inconsistent_rows / total,
        "completeness": 1 - (missing_required_cells / required_cells if required_cells else 0.0),
    }
    dims = {k: round(v, 6) for k, v in dims.items()}
    dims["score"] = round(100 * sum(dims.values()) / 4, 2)
    return dims
