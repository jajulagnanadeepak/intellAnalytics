# API and pipeline image. Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
COPY backend/requirements.txt /tmp/requirements.txt
RUN /venv/bin/pip install -r /tmp/requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/venv/bin:$PATH
# Memory, measured on a 512 MB instance: pyarrow's own allocator kept ~190 MB after the cross-check had finished, numpy's
# BLAS started one thread with its own buffers per visible core (12 on the test machine), glibc kept one arena per thread.
# None of these change a result.
ENV ARROW_DEFAULT_MEMORY_POOL=system OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 MALLOC_ARENA_MAX=2
WORKDIR /app
COPY --from=build /venv /venv
COPY backend /app/backend
COPY dbt /app/dbt
COPY sql /app/sql
RUN useradd --create-home --uid 1000 zippto \
    && mkdir -p /app/data/raw /app/data/staging /app/data/cleaned /app/data/processed /app/data/quarantine /app/data/reports \
    && chown -R zippto /app/data /app/dbt \
    && chmod +x /app/backend/start.sh
USER zippto
WORKDIR /app/backend
# Build the warehouse and the slow analyses now, where memory is plentiful (Render builds: 8 GB), instead of on a small
# server at every start (512 MB, no disk on Render Free). The pipeline runs unchanged; its run record goes into a
# throwaway SQLite file and is copied to the real database at start (app/services/build_import.py).
# Needs internet access to download the dataset. Skip with --build-arg PREBUILD_DATA=false; the server then builds
# the data at start if it has the memory for it.
ARG PREBUILD_DATA=true
RUN if [ "$PREBUILD_DATA" = "true" ]; then \
      export DATA_DIR=/app/data DATABASE_URL=sqlite:////app/data/build_metadata.db ENVIRONMENT=development WARM_CACHE=false LOG_JSON=false \
      && alembic upgrade head && python -m app.cli prebuild \
      && rm -rf /app/data/processed/build /app/data/processed/dbt_target/logs; \
    fi
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import os, urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=4)"
CMD ["./start.sh"]
