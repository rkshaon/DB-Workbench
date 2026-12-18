"""Background connection-test worker."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QRunnable, Signal

from ..domain.profiles import ConnectionProfile
from ..infrastructure.postgres import test_connection
from ..infrastructure.profile_service import ProfileService
from ..logging_setup import redact

logger = logging.getLogger(__name__)


class ConnectionTestSignals(QObject):
    """Signals emitted by a connection-test worker."""

    result_ready = Signal(object)
    failed = Signal(str)
    finished = Signal()


class ConnectionTestTask(QRunnable):
    """Run one read-only PostgreSQL connection test off the GUI thread."""

    def __init__(self, profile: ConnectionProfile, profiles: ProfileService) -> None:
        super().__init__()
        self._profile = profile
        self._profiles = profiles
        self.signals = ConnectionTestSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            password = self._profiles.get_saved_password(self._profile.id)
            result = test_connection(self._profile, password)
        except Exception as exc:
            logger.debug("Connection test failed", exc_info=True)
            self.signals.failed.emit(redact(str(exc)) or "Connection failed")
            self.signals.finished.emit()
            return

        if result.ok:
            self.signals.result_ready.emit(result)
        else:
            self.signals.failed.emit(result.error or "Connection failed")
        self.signals.finished.emit()
