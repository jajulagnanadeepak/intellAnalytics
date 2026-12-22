"""PostgreSQL (application metadata) and DuckDB (analytics) connection management."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

if TYPE_CHECKING:
    import duckdb


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    """Create (once per URL) the SQLAlchemy engine."""
    settings = get_settings()
    url = url or settings.database_url
    kwargs: dict = {"echo": settings.db_echo, "pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = settings.db_pool_size
    return create_engine(url, **kwargs)


def get_sessionmaker(url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), expire_on_commit=False, future=True)


@contextmanager
def session_scope(url: str | None = None) -> Iterator[Session]:
    """Transactional session: commit on success, roll back on error."""
    session = get_sessionmaker(url)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


def check_database() -> bool:
    """Return True when the metadata database answers ``SELECT 1``."""
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return True


@contextmanager
def duckdb_connection(path: Path | None = None, read_only: bool = True) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open the analytical DuckDB warehouse."""
    import duckdb  # here, not at the top: account commands and migrations do not need DuckDB

    path = path or get_settings().duckdb_path
    con = duckdb.connect(str(path), read_only=read_only)
    try:
        yield con
    finally:
        con.close()
