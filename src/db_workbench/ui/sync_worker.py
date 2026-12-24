"""Background data synchronization worker."""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QRunnable, Signal

from ..domain.data_sync import SyncProgressEvent
from ..domain.profiles import ConnectionProfile
from ..infrastructure.profile_service import ProfileService
from ..infrastructure.sync_engine import run_transfer
from ..logging_setup import redact

logger = logging.getLogger(__name__)


class SyncSignals(QObject):
    """Signals emitted by a transfer worker."""

    progress = Signal(object)
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()


class SyncTask(QRunnable):
    """Run one insert-only transfer job off the GUI thread."""

    def __init__(
        self,
        source: ConnectionProfile,
        target: ConnectionProfile,
        selected_tables: tuple[tuple[str, str], ...],
        batch_size: int,
        profiles: ProfileService,
    ) -> None:
        super().__init__()
        self._source = source
        self._target = target
        self._selected_tables = selected_tables
        self._batch_size = batch_size
        self._profiles = profiles
        self._cancel_event = threading.Event()
        self.signals = SyncSignals()
        self.setAutoDelete(True)

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = run_transfer(
                self._source,
                self._profiles.get_saved_password(self._source.id),
                self._target,
                self._profiles.get_saved_password(self._target.id),
                self._selected_tables,
                batch_size=self._batch_size,
                cancel_event=self._cancel_event,
                progress_callback=self._on_progress,
            )
        except Exception as exc:
            logger.debug("Transfer failed", exc_info=True)
            self.signals.failed.emit(redact(str(exc)) or "Transfer failed")
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()

    def _on_progress(self, event: SyncProgressEvent) -> None:
        self.signals.progress.emit(event)
