"""Engine and session factory. SQLite by default, PostgreSQL by URL (ADR D-022)."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL_ENV = "CADSTUDIO_DATABASE_URL"
DEFAULT_SQLITE_PATH = "output/cadstudio.sqlite3"


def default_database_url() -> str:
    """``CADSTUDIO_DATABASE_URL`` if set, else a SQLite file under ``output/``."""
    return os.environ.get(DATABASE_URL_ENV) or sqlite_url(Path(DEFAULT_SQLITE_PATH))


def sqlite_url(path: Path | str) -> str:
    return f"sqlite:///{Path(path).resolve().as_posix()}"


def make_engine(url: str | None = None) -> Engine:
    """Create an engine. SQLite connections enforce foreign keys and wait for locks."""
    url = url or default_database_url()
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, future=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
