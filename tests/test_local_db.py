from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from db_workbench.infrastructure.local_db import (
    create_local_engine,
    create_session_factory,
    default_database_path,
    initialize_local_database,
    run_migrations,
)
from db_workbench.paths import AppPaths, resolve_app_paths


def _app_paths(tmp_path: Path) -> AppPaths:
    env = {
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
    }
    return resolve_app_paths(env=env, home=tmp_path / "home")


def test_run_migrations_creates_only_local_metadata_tables(tmp_path: Path) -> None:
    database_path = tmp_path / "data" / "db-workbench.sqlite3"

    run_migrations(database_path)
    run_migrations(database_path)

    engine = create_local_engine(database_path)
    try:
        table_names = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert table_names == {
        "alembic_version",
        "app_settings",
        "connection_profiles",
        "secret_references",
        "transfer_jobs",
        "table_job_progress",
        "maintenance_audits",
    }


def test_app_settings_schema_is_persisted(tmp_path: Path) -> None:
    database_path = tmp_path / "data" / "db-workbench.sqlite3"
    run_migrations(database_path)

    engine = create_local_engine(database_path)
    try:
        columns = {column["name"] for column in inspect(engine).get_columns("app_settings")}
    finally:
        engine.dispose()

    assert columns == {"key", "value", "updated_at"}


def test_connection_profile_schema_contains_no_password_column(tmp_path: Path) -> None:
    database_path = tmp_path / "data" / "db-workbench.sqlite3"
    run_migrations(database_path)

    engine = create_local_engine(database_path)
    try:
        profile_columns = {
            column["name"] for column in inspect(engine).get_columns("connection_profiles")
        }
        secret_columns = {
            column["name"] for column in inspect(engine).get_columns("secret_references")
        }
    finally:
        engine.dispose()

    assert profile_columns == {
        "id",
        "display_name",
        "host",
        "port",
        "database",
        "username",
        "role",
        "sslmode",
        "created_at",
        "updated_at",
    }
    assert secret_columns == {"profile_id", "reference", "created_at", "updated_at"}


def test_local_engine_enables_sqlite_safety_pragmas(tmp_path: Path) -> None:
    database_path = tmp_path / "data" / "db-workbench.sqlite3"
    run_migrations(database_path)

    engine = create_local_engine(database_path)
    try:
        with engine.connect() as connection:
            foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()
            journal_mode = connection.execute(text("PRAGMA journal_mode")).scalar()
    finally:
        engine.dispose()

    assert foreign_keys == 1
    assert journal_mode == "wal"


def test_session_factory_can_write_settings_without_storing_secrets(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "data" / "db-workbench.sqlite3"
    run_migrations(database_path)

    engine = create_local_engine(database_path)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            session.execute(
                text(
                    "INSERT INTO app_settings (key, value, updated_at) "
                    "VALUES (:key, :value, CURRENT_TIMESTAMP)"
                ),
                {"key": "theme", "value": "dark"},
            )
            session.commit()

        with session_factory() as session:
            value = session.execute(
                text("SELECT value FROM app_settings WHERE key = :key"),
                {"key": "theme"},
            ).scalar()
    finally:
        engine.dispose()

    assert value == "dark"


def test_initialize_local_database_uses_xdg_data_path(tmp_path: Path) -> None:
    app_paths = _app_paths(tmp_path)

    database_path = initialize_local_database(app_paths)

    assert database_path == default_database_path(app_paths)
    assert database_path.is_file()


def test_initialize_local_database_accepts_packaged_migrations_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
    monkeypatch.setenv("DB_WORKBENCH_MIGRATIONS_DIR", str(migrations_dir))
    app_paths = _app_paths(tmp_path)

    database_path = initialize_local_database(app_paths)

    assert database_path.is_file()
