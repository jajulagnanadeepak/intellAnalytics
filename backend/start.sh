#!/bin/sh
# Container start. The server opens its port at once (app/asgi.py); behind it the migrations run, the application
# loads, and the pipeline starts in the background when there is no warehouse yet. See app/asgi.py.
# One worker on purpose: caches and the pipeline lock live in the process.
# PORT is set by the host (Render, Docker Compose); 8000 is only the default for a plain `docker run`.
set -eu
export PGCONNECT_TIMEOUT="${PGCONNECT_TIMEOUT:-15}"
echo "starting on 0.0.0.0:${PORT:-8000} (ENVIRONMENT=${ENVIRONMENT:-development})"
exec uvicorn app.asgi:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
  --timeout-graceful-shutdown 20
