# API and pipeline image. Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
COPY backend/requirements.txt /tmp/requirements.txt
RUN /venv/bin/pip install -r /tmp/requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/venv/bin:$PATH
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
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import os, urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=4)"
CMD ["./start.sh"]
