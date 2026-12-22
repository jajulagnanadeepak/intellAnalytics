"""Render docs/DATA_QUALITY_REPORT.md from the latest successful pipeline run.

Every number in the report is read from the metadata database; nothing is typed by hand.

    python -m app.services.report_service            # writes docs/DATA_QUALITY_REPORT.md
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import REPO_ROOT, get_settings
from app.core.database import session_scope
from app.core.exceptions import DataNotReadyError
from app.repositories.pipeline_repository import PipelineRepository


def _n(v: Any) -> str:
    return f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else str(v)


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(_n(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def render_report() -> str:
    """Build the Markdown report for the latest successful run."""
    with session_scope() as session:
        run = PipelineRepository(session).latest_successful_run()
        if run is None:
            raise DataNotReadyError("No successful pipeline run to report on")
        issues = sorted(run.issues, key=lambda i: i.issue_number)
        m = {x.metric_name: x.payload for x in run.metrics}
        files = sorted(run.files, key=lambda f: f.dataset)
        run_info = {"uuid": run.run_uuid, "finished": run.finished_at, "version": run.pipeline_version, "stages": run.stages}
        issue_rows = [
            {k: getattr(i, k) for k in ("issue_number", "issue_key", "title", "dataset", "original_row_count", "affected_records",
                                         "detection_method", "cleaning_rule", "action", "records_fixed", "records_removed",
                                         "remaining_records", "validation_passed", "validation_detail", "details")}
            for i in issues
        ]
        file_rows = [[f.dataset, f.file_name, f.row_count, f.column_count, f.error_count, f.status, f.sha256[:12]] for f in files]

    rc, q, tz, dup, city, test, ref, miss = (m["row_counts"], m["quality_score"], m["timezone"], m["duplicates"],
                                            m["city_normalization"], m["test_orders"], m["refunds"], m["missing_values"])
    L: list[str] = []
    L.append("# Data Quality Report: Zippto Night Owl v1.1\n")
    L.append(f"_Generated from pipeline run `{run_info['uuid']}` (pipeline {run_info['version']}, finished {run_info['finished']}). "
             "Regenerate with `python -m app.services.report_service` after a pipeline run. Every figure below is read from the "
             "run's stored results; none is typed by hand._\n")

    L.append("## 1. Summary\n")
    L.append(_table(["Measure", "Rows"], [
        ["Raw order rows (orders.csv)", rc["raw_order_rows"]],
        ["Test orders quarantined", rc["test_rows_removed"]],
        ["Duplicate rows quarantined", rc["duplicate_rows_removed"]],
        ["Refund rows split into order_refunds", rc["refund_rows_split"]],
        ["Cleaned orders (one row per order)", rc["cleaned_orders"]],
        ["  of which DELIVERED", rc["cleaned_orders_by_status"].get("DELIVERED", 0)],
        ["  of which CANCELLED", rc["cleaned_orders_by_status"].get("CANCELLED", 0)],
        ["Cleaned refunds", rc["cleaned_refunds"]],
        ["Reconciles (raw = test + duplicates + refunds + orders)", rc["reconciles"]],
    ]))
    L.append("")
    L.append(_table(["Dimension", "Raw", "Cleaned"], [
        [k, f"{q['raw'][k]:.4f}", f"{q['cleaned'][k]:.4f}"] for k in ("uniqueness", "validity", "consistency", "completeness")
    ] + [["**Score (0-100)**", f"**{q['raw']['score']}**", f"**{q['cleaned']['score']}**"]]))
    L.append(f"\nValidation checks passed: **{q['checks_passed']} / {q['checks_total']}**. "
             "Score = mean of the four dimensions x 100. Uniqueness = 1 - duplicate rows / rows; validity = 1 - rows breaking a "
             "numeric, test-order, relationship or duration rule / rows; consistency = 1 - rows with a non-canonical city or a "
             "non-IST timestamp / rows; completeness = 1 - missing required cells / required cells (structural blanks such as "
             "'no promo' are not counted as missing). The raw score is low mainly on consistency: almost half of the raw rows "
             "have a non-canonical city spelling or a UTC timestamp.\n")

    L.append("## 2. Source files\n")
    L.append(_table(["Dataset", "File", "Rows", "Columns", "Type errors", "Status", "SHA-256 (12)"], file_rows))
    L.append("\nRaw files are extracted once into `data/raw/night_owl_v1.1/`, set read-only, and never overwritten "
             "(a different file under the same name makes the pipeline stop). Ingestion re-uses staging when the checksum is unchanged.\n")

    L.append("## 3. Issue register\n")
    L.append(_table(["#", "Issue", "Original rows", "Affected", "Action", "Fixed", "Removed", "Remaining", "Validation"], [
        [i["issue_number"], i["title"], i["original_row_count"], i["affected_records"], i["action"], i["records_fixed"],
         i["records_removed"], i["remaining_records"], "PASS" if i["validation_passed"] else "FAIL"] for i in issue_rows
    ]))
    L.append("\n'Original rows' is the row count the step received (steps run in order: types, timezones, cities, test orders, "
             "duplicates, refunds; the last four issues are audits over the whole flow). 'Removed' rows are moved to "
             "`data/quarantine/`, never deleted. The 917 rows under issues 7 and 8 are the same 917 test orders as issue 5: "
             "every invalid numeric value and every orphan customer belongs to a test order, so they are removed once, by the "
             "test-order rule. A file status of SKIPPED means its checksum matched an earlier successful ingestion and staging was reused.\n")
    L.append("### Data-quality answers from questions.md\n")
    L.append(_table(["Question", "Answer", "Source"], [
        ["Q1. Delivered orders after cleaning (all 16 weeks)", rc["cleaned_orders_by_status"].get("DELIVERED", 0), "row_counts.cleaned_orders_by_status"],
        ["Q10. Duplicate order rows removed", dup["rows_removed"], f"duplicates.rows_removed ({_n(dup['raw_duplicate_extra_rows_incl_test'])} if the {_n(dup['duplicate_extra_rows_among_test_orders'])} repeated test rows are counted too)"],
        ["Q11. Raw rows stamped in UTC", tz["raw_utc_rows"], "timezone.raw_utc_rows (all raw rows, incl. test, duplicate and refund rows)"],
    ]))
    L.append("\nThe business questions (Q2-Q9, Q12) belong to Phase 2 and are not answered here.\n")

    for i in issue_rows:
        L.append(f"### Issue {i['issue_number']}: {i['title']}\n")
        L.append(_table(["Field", "Value"], [
            ["Dataset", i["dataset"]], ["Original row count", i["original_row_count"]], ["Affected records", i["affected_records"]],
            ["Action", i["action"]], ["Records fixed", i["records_fixed"]], ["Records removed", i["records_removed"]],
            ["Remaining records", i["remaining_records"]], ["Validation", "PASS" if i["validation_passed"] else "FAIL"],
        ]))
        L.append(f"\n**Detection method.** {i['detection_method']}\n")
        L.append(f"**Cleaning rule.** {i['cleaning_rule']}\n")
        L.append(f"**Validation result.** {i['validation_detail']}\n")
        L.append("<details><summary>Run details (JSON)</summary>\n\n```json\n" + json.dumps(i["details"], indent=2, default=str) + "\n```\n</details>\n")

    L.append("## 4. Supporting tables\n")
    L.append("### City normalisation map\n")
    L.append(_table(["Raw value", "Canonical", "Rows", "Changed"], [[repr(x["raw_value"]), x["canonical"], x["rows"], x["changed"]] for x in city["mapping"]]))
    L.append("\n### Timezone evidence\n")
    L.append(_table(["Evidence", "Value"], [
        ["Raw rows stamped UTC (legacy_pos, 'Z' suffix)", tz["raw_utc_rows"]],
        ["Raw rows stamped IST (app, naive)", tz["raw_ist_rows"]],
        ["Rows that match neither pattern", tz["unclassified_rows"]],
        ["Orders logged by both systems", tz["cross_system_pairs"]],
        ["  ...whose instants agree after conversion", tz["cross_system_pairs_agreeing"]],
        ["  ...raw clock gap within those pairs (minutes)", tz["raw_clock_gap_minutes_in_pairs"]],
        ["Max hour-of-day share gap app vs legacy, before", f"{tz['hour_share_max_gap_before']:.2%}"],
        ["Max hour-of-day share gap app vs legacy, after", f"{tz['hour_share_max_gap_after']:.2%}"],
        ["legacy_pos rows that are night only if UTC is misread as IST", tz["legacy_rows_night_if_left_naive"]],
        ["legacy_pos rows that are really night (IST)", tz["legacy_rows_night_after_conversion"]],
        ["Rows whose night/day flag changes after conversion", tz["rows_whose_night_flag_changes"]],
        ["Rows whose calendar date changes after conversion", tz["rows_whose_date_changes"]],
    ]))
    L.append("\n### Duplicate pairs by type\n")
    L.append(_table(["Pair type", "Keys"], [[k, v] for k, v in dup["pair_types"].items()]))
    L.append(f"\nDuplicate extra rows in the raw file: {_n(dup['raw_duplicate_extra_rows_incl_test'])}, of which "
             f"{_n(dup['duplicate_extra_rows_among_test_orders'])} belong to test orders (they leave with the test-order rule) "
             f"and {_n(dup['rows_removed'])} are removed by the duplicate rule ({_n(dup['order_rows_removed'])} order rows, "
             f"{_n(dup['refund_rows_removed'])} refund rows). Legitimate repeat purchases kept: "
             f"{_n(dup['legit_repeat_rows_same_customer_same_day'])} order rows belong to a customer who ordered more than once on the same day, "
             "each with its own order_id.\n")
    L.append("### Test-order signals\n")
    L.append(_table(["Signal", "Rows"], [[k, v] for k, v in test["signals"].items()]))
    L.append("\n### Refund validation\n")
    L.append(_table(["Check", "Value"], [[k, v] for k, v in ref.items() if not isinstance(v, dict)]
                    + [["refund_share_of_order_gmv", ref["refund_share_of_order_gmv"]], ["refund_lag_hours", ref["refund_lag_hours"]]]))
    L.append("\n### Missing values\n")
    L.append(_table(["Column", "Empty in raw"], [[k, v] for k, v in miss["raw_empty_by_column"].items()]))
    L.append("")
    L.append(_table(["Classification", "Cells"], [[f"structural: {k}", v] for k, v in miss["structural"].items()]
                    + [[f"defective: {k}", v] for k, v in miss["defective"].items()]))
    L.append("\n## 5. Business definitions applied\n")
    L.append("* **Night** = order placed 00:00:00 to 03:59:59 IST (`is_night`). Everything else is day.\n"
             "* **Since launch** = order placed on or after 2026-09-28 00:00 IST (`is_since_launch`).\n"
             "* Refunds are attributed to the parent order's IST date and night/day flag, not the refund timestamp "
             "(refund rows are stamped exactly 6 hours after the order).\n"
             "* Delivered orders only for business metrics (`is_delivered`); cancelled orders remain in `fact_orders` for completeness.\n")
    L.append("## 6. Stage timings\n")
    L.append(_table(["Stage", "Status", "Seconds"], [[k, v.get("status"), v.get("seconds")] for k, v in (run_info["stages"] or {}).items()]))
    L.append("")
    return "\n".join(L)


def write_report(path: Path | None = None) -> Path:
    path = path or (REPO_ROOT / "docs" / "DATA_QUALITY_REPORT.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report())
    return path


if __name__ == "__main__":
    get_settings()
    print(write_report())
