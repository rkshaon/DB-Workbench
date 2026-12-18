"""Background metadata worker."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from ..logging_setup import redact

logger = logging.getLogger(__name__)


class MetadataSignals(QObject):
    """Signals emitted by a metadata worker."""

    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()


class MetadataTask(QRunnable):
    """Run one read-only metadata operation off the GUI thread."""

    def __init__(self, operation: Callable[[], object]) -> None:
        super().__init__()
        self._operation = operation
        self.signals = MetadataSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result = self._operation()
        except Exception as exc:
            logger.debug("Metadata operation failed", exc_info=True)
            self.signals.failed.emit(redact(str(exc)) or "Metadata operation failed")
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()
