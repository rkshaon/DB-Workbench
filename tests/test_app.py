from pathlib import Path

from sqlalchemy import create_engine, inspect

from db_workbench.app import bootstrap
from db_workbench.logging_setup import shutdown_logging


def test_bootstrap_prepares_logging_and_local_metadata(temp_home: Path) -> None:
    try:
        context = bootstrap()
    finally:
        shutdown_logging()

    log_file = context.paths.state_dir / "db-workbench.log"
    assert log_file.is_file()
    assert "Starting DB Workbench" in log_file.read_text(encoding="utf-8")
    assert context.database_path.is_file()
    assert context.secret_store.status().backend

    engine = create_engine(
        f"sqlite:///{context.database_path}",
        connect_args={"check_same_thread": False},
    )
    try:
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            "app_settings",
            "connection_profiles",
            "secret_references",
            "transfer_jobs",
            "table_job_progress",
            "maintenance_audits",
        }
    finally:
        engine.dispose()
        context.engine.dispose()
