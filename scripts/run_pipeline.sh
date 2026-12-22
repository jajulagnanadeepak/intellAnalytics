#!/usr/bin/env bash
# Run acquire -> ingest -> clean -> dbt build -> persist, then refresh the data-quality report.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
python -m app.pipelines.run "$@"
python -m app.services.report_service
