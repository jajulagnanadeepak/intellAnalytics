#!/bin/sh
# Container start: migrate, build the warehouse if there is none yet, serve.
# One worker on purpose: caches and the pipeline lock live in the process.
set -eu
alembic upgrade head
if [ "${RUN_PIPELINE_IF_EMPTY:-true}" = "true" ] && [ ! -f "${DATA_DIR:-/app/data}/processed/warehouse.duckdb" ]; then
  echo "No warehouse found: the pipeline runs in the background. The API answers data_not_ready until it is done."
  (python -m app.pipelines.run || echo "Pipeline failed; see the pipeline page") &
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
