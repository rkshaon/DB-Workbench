"""Application bootstrap entry point."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from .config import APP_DISPLAY_NAME, APP_VERSION, DEFAULT_LOG_LEVEL
from .infrastructure.local_db import initialize_local_database
from .infrastructure.secrets import KeyringSecretStore, SecretStore
from .logging_setup import configure_logging
from .paths import AppPaths, ensure_app_directories, resolve_app_paths

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AppContext:
    """Resolved runtime locations for the application."""

    paths: AppPaths
    database_path: Path
    secret_store: SecretStore


def bootstrap() -> AppContext:
    """Prepare paths, logging, and local metadata before user-facing work."""

    paths = ensure_app_directories(resolve_app_paths())
    configure_logging(paths, DEFAULT_LOG_LEVEL)
    database_path = initialize_local_database(paths)
    secret_store = KeyringSecretStore()
    if not secret_store.is_available():
        logger.warning("Secure secret storage is unavailable; secret operations are disabled.")
    logger.info("Starting %s %s", APP_DISPLAY_NAME, APP_VERSION)
    return AppContext(
        paths=paths,
        database_path=database_path,
        secret_store=secret_store,
    )


def main() -> int:
    """Run the current application bootstrap."""

    bootstrap()
    logger.info("Stopped %s %s", APP_DISPLAY_NAME, APP_VERSION)
    return 0
