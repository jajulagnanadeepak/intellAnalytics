"""Environment-based configuration.

All settings are read from environment variables (or a ``.env`` file at the
repository root). Nothing secret is hard-coded: the defaults only point at a
local development database and local folders.
"""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
IST = ZoneInfo("Asia/Kolkata")
ENVIRONMENTS = ("development", "test", "production")


class Settings(BaseSettings):
    """Application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore", populate_by_name=True
    )

    app_name: str = "Zippto Intelligence - Night Owl Delivery Analytics"
    environment: str = Field(default="development", description="development | test | production")
    log_level: str = "INFO"
    log_json: bool = True

    # Persistent application data (pipeline runs, file metadata, data-quality results).
    # Either set DATABASE_URL, or the POSTGRES_* parts below. No credential is hard-coded.
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL", repr=False)
    postgres_user: str = "zippto"
    postgres_password: str = Field(default="", repr=False)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "zippto"
    db_pool_size: int = 5
    db_echo: bool = False

    # Data lake folders.
    data_dir: Path = REPO_ROOT / "data"
    dataset_url: str = (
        "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
    )
    # Optional local copy of the dataset zip, used when the URL cannot be reached.
    dataset_zip_path: Path | None = None
    dataset_name: str = "night_owl_v1.1"

    # Analytical warehouse.
    duckdb_filename: str = "warehouse.duckdb"
    dbt_project_dir: Path = REPO_ROOT / "dbt"
    sql_dir: Path = REPO_ROOT / "sql"

    # Statistical analysis (fixed seed: the same warehouse always gives the same intervals).
    analysis_seed: int = 20260928
    bootstrap_replicates: int = 2_000
    permutation_replicates: int = 2_000
    warm_cache: bool = Field(default=True, description="Run the slow analyses in the background at start and after a pipeline run")

    # Ingestion.
    ingest_batch_size: int = 50_000
    max_logged_errors_per_file: int = 200

    # Sign-in. SECRET_KEY signs session tokens; production refuses to start without it.
    secret_key: str = Field(default="", repr=False)
    session_hours: int = Field(default=8, ge=1, le=72)
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    cors_origins: str = Field(default="", description="Comma-separated origins; empty = same origin only")
    # Self-service sign-up. New accounts get the read-only "viewer" role; an administrator grants more.
    # Unset: open in development and test, closed in production.
    allow_registration: bool | None = None
    # Development only: when both are set and the database has no accounts yet, an administrator is created at start.
    dev_admin_email: str = ""
    dev_admin_password: str = Field(default="", repr=False)
    dev_admin_name: str = "Development Administrator"

    # Language model for the data assistant. Without it the assistant answers from its verified question set only.
    llm_provider: Literal["none", "gemini", "openai"] = "none"  # "openai" = any OpenAI-compatible endpoint
    llm_api_key: str = Field(default="", repr=False)
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: float = 30.0

    # Limits for user-written and generated SQL.
    sql_timeout_seconds: float = 10.0
    sql_max_rows: int = 1_000

    # A run still marked RUNNING after this long is treated as crashed.
    pipeline_stale_minutes: int = 60
    # Container memory the pipeline needs (measured: fails at 1.2 GB, succeeds at 1.5 GB). Below it the automatic
    # first-start run is skipped with a clear message instead of being killed on every boot. 0 turns the check off.
    pipeline_min_memory_mb: int = Field(default=1500, ge=0)

    # Business definitions (fixed by questions.md, applied everywhere).
    night_start_hour_ist: int = 0
    night_end_hour_ist: int = 4  # exclusive
    launch_ts_ist: datetime = datetime(2026, 9, 28, 0, 0, tzinfo=IST)

    @field_validator("environment", mode="before")
    @classmethod
    def _environment(cls, value: object) -> str:
        """Accept "Production", " production " or "'production'" as typed into a dashboard; refuse anything else.

        An unknown value must stop the start: silently running a public server in development mode would turn off
        secure cookies and the SECRET_KEY check and open self-service sign-up.
        """
        text = str(value).strip().strip("\"'").strip().lower()
        if text not in ENVIRONMENTS:
            raise ValueError(f"ENVIRONMENT must be one of {', '.join(ENVIRONMENTS)}, not {str(value)!r}")
        return text

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL for the metadata database."""
        if self.database_url_override:
            url = self.database_url_override
            for prefix in ("postgres://", "postgresql://"):  # as handed out by Render, Supabase and others
                if url.startswith(prefix):
                    return "postgresql+psycopg://" + url.removeprefix(prefix)
            return url
        from urllib.parse import quote_plus

        auth = self.postgres_user + (f":{quote_plus(self.postgres_password)}" if self.postgres_password else "")
        return f"postgresql+psycopg://{auth}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def registration_open(self) -> bool:
        return self.allow_registration if self.allow_registration is not None else not self.is_production

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider != "none" and bool(self.llm_model) and bool(self.llm_api_key or self.llm_base_url)

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def raw_dataset_dir(self) -> Path:
        return self.raw_dir / self.dataset_name

    @property
    def staging_dir(self) -> Path:
        return self.data_dir / "staging"

    @property
    def cleaned_dir(self) -> Path:
        return self.data_dir / "cleaned"

    @property
    def quarantine_dir(self) -> Path:
        return self.data_dir / "quarantine"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def duckdb_path(self) -> Path:
        return self.processed_dir / self.duckdb_filename


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings object."""
    return Settings()
