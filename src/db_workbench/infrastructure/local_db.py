"""Local SQLite database setup and migration execution."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, NullPool, create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from ..paths import AppPaths, ensure_app_directories

DATABASE_FILE_NAME = "db-workbench.sqlite3"
BUSY_TIMEOUT_MS = 5_000


def default_database_path(app_paths: AppPaths) -> Path:
    return app_paths.data_dir / DATABASE_FILE_NAME


def build_database_url(database_path: Path) -> URL:
    return URL.create(drivername="sqlite", database=str(database_path))


def _configure_sqlite_connection(dbapi_connection: Any, connection_record: Any) -> None:
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return

    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def create_local_engine(database_path: Path) -> Engine:
    database_path.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        build_database_url(database_path),
        poolclass=NullPool,
        connect_args={
            "check_same_thread": True,
            "timeout": BUSY_TIMEOUT_MS / 1_000,
        },
    )
    event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def _find_migrations_dir() -> Path:
    configured = os.environ.get("DB_WORKBENCH_MIGRATIONS_DIR", "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if (candidate / "env.py").is_file():
            return candidate
        raise RuntimeError("Configured migrations directory is invalid")

    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "migrations"
        if (candidate / "env.py").is_file():
            return candidate

    raise RuntimeError("Unable to locate Alembic migrations directory")


def run_migrations(database_path: Path, migrations_dir: Path | None = None) -> None:
    """Upgrade the local metadata database to the latest revision."""

    database_path.parent.mkdir(parents=True, exist_ok=True)
    script_location = migrations_dir if migrations_dir is not None else _find_migrations_dir()

    config = Config()
    config.set_main_option("script_location", str(script_location))
    config.set_main_option("sqlalchemy.url", str(build_database_url(database_path)))

    command.upgrade(config, "head")


def initialize_local_database(app_paths: AppPaths) -> Path:
    """Create and migrate the local metadata database under the XDG data path."""

    ensure_app_directories(app_paths)
    database_path = default_database_path(app_paths)
    run_migrations(database_path)
    return database_path
