"""Application bootstrap entry point."""

from __future__ import annotations

import logging

from .config import APP_DISPLAY_NAME, APP_VERSION, DEFAULT_LOG_LEVEL
from .logging_setup import configure_logging
from .paths import AppPaths, ensure_app_directories, resolve_app_paths

logger = logging.getLogger(__name__)


def bootstrap() -> AppPaths:
    """Prepare paths and logging before any user-facing work starts."""

    paths = ensure_app_directories(resolve_app_paths())
    configure_logging(paths, DEFAULT_LOG_LEVEL)
    logger.info("Starting %s %s", APP_DISPLAY_NAME, APP_VERSION)
    return paths


def main() -> int:
    """Run the current application bootstrap."""

    bootstrap()
    logger.info("Stopped %s %s", APP_DISPLAY_NAME, APP_VERSION)
    return 0
