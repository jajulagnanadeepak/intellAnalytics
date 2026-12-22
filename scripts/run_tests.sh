#!/usr/bin/env bash
# Unit + integration tests (integration needs the dataset zip; it is skipped otherwise).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend" && python -m pytest "$@"
