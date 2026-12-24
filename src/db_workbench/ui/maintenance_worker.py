"""Background maintenance worker."""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QRunnable, Signal

from ..domain.maintenance import (
    MaintenanceOperation,
    MaintenanceTableResult,
)
from ..domain.profiles import ConnectionProfile
from ..infrastructure.maintenance_service import MaintenanceService
from ..logging_setup import redact

logger = logging.getLogger(__name__)


class MaintenanceSignals(QObject):
    """Signals emitted by a maintenance worker."""

    progress = Signal(object)
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()


class MaintenanceTask(QRunnable):
    """Run one approved maintenance operation off the GUI thread."""

    def __init__(
        self,
        target: ConnectionProfile,
        operation: MaintenanceOperation,
        selected_tables: tuple[tuple[str, str], ...],
        service: MaintenanceService,
    ) -> None:
        super().__init__()
        self._target = target
        self._operation = operation
        self._selected_tables = selected_tables
        self._service = service
        self._cancel_event = threading.Event()
        self.signals = MaintenanceSignals()
        self.setAutoDelete(True)

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = self._service.execute(
                self._target,
                self._operation,
                self._selected_tables,
                cancel_event=self._cancel_event,
                progress_callback=self._on_progress,
            )
        except Exception as exc:
            logger.debug("Maintenance failed", exc_info=True)
            self.signals.failed.emit(redact(str(exc)) or "Maintenance failed")
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()

    def _on_progress(self, result: MaintenanceTableResult) -> None:
        self.signals.progress.emit(result)
