# Pipeline Guide

## Ingestion workflow

```mermaid
flowchart TD
    start([python -m app.pipelines.run]) --> run[create pipeline_runs row<br/>status RUNNING]
    run --> acq{zip in data/raw/_archive?}
    acq -- yes --> ext
    acq -- no --> dl[download DATASET_URL] -- fails --> local[copy DATASET_ZIP_PATH] --> ext
    dl -- ok --> ext[extract safe members<br/>chmod 444, never overwrite]
    ext --> loop[for each dataset contract]
    loop --> sha[SHA-256 of raw file]
    sha --> same{same checksum ingested OK<br/>and staging matches?}
    same -- yes, no --force --> skip[status SKIPPED<br/>reuse staging]
    same -- no --> cols[read first batch<br/>validate columns vs contract]
    cols -- missing column --> fail[status FAILED<br/>run FAILED]
    cols --> batch[batches of INGEST_BATCH_SIZE rows<br/>type-validate every value<br/>sample errors to ingestion_errors]
    batch --> write[append lineage cols<br/>write temp parquet]
    write --> swap[atomic rename to staging/dataset.parquet<br/>discover schema, status SUCCESS]
    skip & swap --> clean[cleaning.clean_all<br/>10 audited issues]
    clean --> out[cleaned/*.parquet + quarantine/*.parquet]
    out --> dbt[dbt build in child process<br/>22 models, 73 tests]
    dbt --> persist[dq_issues + dq_metrics<br/>run SUCCESS + score]
    persist --> json[processed/dq_results.json]
```

## Commands

```bash
# one-time
cp .env.example .env            # set POSTGRES_PASSWORD (and DATASET_ZIP_PATH if the URL is blocked)
pip install -r backend/requirements.txt
cd backend && alembic upgrade head

# run (idempotent; unchanged files are SKIPPED)
python -m app.pipelines.run
python -m app.pipelines.run --force       # re-ingest every file
python -m app.pipelines.run --skip-dbt    # stop after the cleaned layer

# refresh the report from the latest successful run
python -m app.services.report_service

# rebuild only the star schema (after cleaned/ exists)
cd ../dbt && ZIPPTO_CLEANED_DIR=../data/cleaned ZIPPTO_DUCKDB_PATH=../data/processed/warehouse.duckdb \
  dbt build --profiles-dir .
```

`scripts/run_pipeline.sh` runs the pipeline and the report in one go.

After a pipeline run, `python -m app.services.analytics_report_service` rewrites the analytics documents and charts.

## Stages

| Stage | Input | Output | Recorded in |
|---|---|---|---|
| acquire | URL or `DATASET_ZIP_PATH` | `data/raw/_archive/*.zip`, `data/raw/night_owl_v1.1/*`, manifest JSON | `pipeline_runs.stages.acquire` |
| ingest | raw files | `data/staging/<dataset>.parquet` | `file_ingestions`, `ingestion_errors` |
| clean | staging parquet | `data/cleaned/*.parquet`, `data/quarantine/*.parquet` | `dq_issues`, `dq_metrics` |
| model | cleaned parquet | `data/processed/warehouse.duckdb` (`staging.*` views, `analytics.*` tables) | `pipeline_runs.stages.model`, `dq_metrics.dbt` |

## Ingestion framework details

* **Contracts** (`app/pipelines/contracts.py`) declare each file's columns, types (`id`, `string`, `int`, `float`,
  `bool`, `date`, `timestamp`, `enum`), nullability, regex patterns and foreign keys. They were written after
  profiling the files.
* **Supported formats:** CSV (streamed in chunks) and JSON (object or list of objects). Add a reader in
  `_read_batches` to support more.
* **Schema discovery** stores, per column, the inferred type, empty count, distinct count, samples and the top
  "value shapes" (digits replaced by 9), which is how the two timestamp formats were found.
* **Column validation:** missing required columns raise `SchemaValidationError` (file FAILED); unexpected columns
  and order changes are recorded as drift.
* **Type validation** counts every violation per `column:error_type` and keeps up to
  `MAX_LOGGED_ERRORS_PER_FILE` sample rows (row number, raw value) in `ingestion_errors`. Values are not changed.
* **Lineage columns** on every staged row: `_source_file`, `_source_row_number` (1-based line in the file, header =
  1), `_batch_number`, `_run_id`, `_ingested_at`, `_file_sha256`. They flow into cleaned tables and `fact_orders`.
* **Status values:** files `PENDING → RUNNING → SUCCESS | FAILED | SKIPPED`; runs `RUNNING → SUCCESS | FAILED`
  with the error message stored on failure.

## Cleaning order and why

1. **Types** first, so every later rule compares numbers, not strings.
2. **Timezones** before duplicates, because half of the duplicate pairs only match once UTC and IST agree.
3. **Cities** before duplicates for the same reason (copies differ only in spelling).
4. **Test orders** before duplicates so that duplicated test rows are not counted as business duplicates.
5. **Duplicates** on `order_id`, after normalisation, with a conflict check.
6. **Refunds** last, once each refund row is unique, so parent links can be validated one to one.
7. Audits for missing values, numeric validity, relationships and delivery durations compare the state before
   test removal with the final state.

## Adding a new source file

1. Add a `DatasetContract` to `contracts.py` and register it in `CONTRACTS`.
2. Add typing for it in `cleaning.clean_dimensions` (or a dedicated step with an `IssueResult`).
3. Add `dbt/models/staging/stg_<name>.sql` and a mart if needed, with tests in the YAML.
4. Add unit tests with a small synthetic file.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Could not download the dataset and no DATASET_ZIP_PATH fallback` | Network blocks the URL. Put the zip in `data/raw/_archive/` or set `DATASET_ZIP_PATH`. |
| `Raw file already exists with different content` | A new dataset version under the same name. Use a new `DATASET_NAME`; raw files are never overwritten. |
| `/health/ready` returns 503 | Database down or warehouse not built: check `checks` in the response, run the pipeline. |
| API returns `data_not_ready` | No successful run in the metadata DB yet. |
| "The new warehouse was built but the old file is still in use" (Windows) | A program such as a database viewer holds `warehouse.duckdb` open. Close it and run again. |
