"""Application bootstrap entry point."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import Engine

from .config import (
    APP_DIRECTORY_NAME,
    APP_DISPLAY_NAME,
    APP_VERSION,
    DEFAULT_LOG_LEVEL,
)
from .infrastructure.job_repository import JobRepository
from .infrastructure.job_service import JobService
from .infrastructure.local_db import create_local_engine, initialize_local_database
from .infrastructure.maintenance_repository import MaintenanceRepository
from .infrastructure.maintenance_service import MaintenanceService
from .infrastructure.profile_repository import ProfileRepository
from .infrastructure.profile_service import ProfileService
from .infrastructure.secrets import KeyringSecretStore, SecretStore
from .logging_setup import configure_logging
from .paths import AppPaths, ensure_app_directories, resolve_app_paths
from .ui.main_window import MainWindow

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AppContext:
    """Resolved runtime locations for the application."""

    paths: AppPaths
    database_path: Path
    secret_store: SecretStore
    profiles: ProfileService
    jobs: JobService
    maintenance: MaintenanceService
    engine: Engine


def bootstrap() -> AppContext:
    """Prepare paths, logging, and local metadata before user-facing work."""

    paths = ensure_app_directories(resolve_app_paths())
    configure_logging(paths, DEFAULT_LOG_LEVEL)
    database_path = initialize_local_database(paths)
    engine = create_local_engine(database_path)
    secret_store = KeyringSecretStore()
    profiles = ProfileService(ProfileRepository(engine), secret_store)
    jobs = JobService(JobRepository(engine), profiles)
    maintenance = MaintenanceService(profiles, MaintenanceRepository(engine))
    jobs.mark_interrupted_jobs()
    if not secret_store.is_available():
        logger.warning("Secure secret storage is unavailable; secret operations are disabled.")
    logger.info("Starting %s %s", APP_DISPLAY_NAME, APP_VERSION)
    return AppContext(
        paths=paths,
        database_path=database_path,
        secret_store=secret_store,
        profiles=profiles,
        jobs=jobs,
        maintenance=maintenance,
        engine=engine,
    )


def main(argv: list[str] | None = None) -> int:
    """Run the desktop application shell."""

    application = QApplication(argv if argv is not None else sys.argv)
    application.setApplicationName(APP_DIRECTORY_NAME)
    application.setApplicationDisplayName(APP_DISPLAY_NAME)
    application.setApplicationVersion(APP_VERSION)
    application.setOrganizationName(APP_DISPLAY_NAME)

    try:
        context = bootstrap()
    except Exception:
        logger.exception("Application startup failed")
        QMessageBox.critical(
            None,
            APP_DISPLAY_NAME,
            "Startup failed. See the application log for details.",
        )
        return 1

    try:
        window = MainWindow(context)
        window.show()
        return application.exec()
    finally:
        context.engine.dispose()
