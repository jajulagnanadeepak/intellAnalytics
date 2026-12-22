#!/usr/bin/env bash
# One-time local setup: install dependencies and apply database migrations.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ -f "$ROOT/.env" ]] || { cp "$ROOT/.env.example" "$ROOT/.env"; echo "created .env from .env.example: edit POSTGRES_PASSWORD"; }
python -m pip install -r "$ROOT/backend/requirements.txt"
cd "$ROOT/backend" && alembic upgrade head
