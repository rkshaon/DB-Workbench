from pathlib import Path

from PySide6.QtWidgets import QLabel
from pytest import MonkeyPatch
from pytestqt.qtbot import QtBot

from db_workbench.app import AppContext, bootstrap
from db_workbench.infrastructure.secrets import SecretStoreStatus
from db_workbench.logging_setup import shutdown_logging
from db_workbench.ui.main_window import MainWindow


class UnavailableSecretStore:
    def status(self) -> SecretStoreStatus:
        return SecretStoreStatus(
            available=False,
            backend="test.fail.Keyring",
            reason="test unavailable",
        )

    def is_available(self) -> bool:
        return False

    def set_secret(self, reference: str, secret: str) -> None:
        raise RuntimeError("unused")

    def get_secret(self, reference: str) -> str | None:
        raise RuntimeError("unused")

    def delete_secret(self, reference: str) -> None:
        raise RuntimeError("unused")


def test_main_window_shows_startup_state(
    qtbot: QtBot,
    temp_home: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    try:
        context = bootstrap()
    finally:
        shutdown_logging()

    window = MainWindow(context)
    qtbot.addWidget(window)

    label_texts = {label.text() for label in window.centralWidget().findChildren(QLabel)}

    assert window.windowTitle() == "DB Workbench 0.1.0"
    assert "Connection profiles" in label_texts
    assert window.statusBar().currentMessage() in {
        "Ready",
        "Secure secret storage unavailable; secret operations are disabled.",
    }


def test_main_window_reports_unavailable_secret_storage(
    qtbot: QtBot,
    temp_home: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    try:
        context = bootstrap()
    finally:
        shutdown_logging()

    context = AppContext(
        paths=context.paths,
        database_path=context.database_path,
        secret_store=UnavailableSecretStore(),
        profiles=context.profiles,
        jobs=context.jobs,
        maintenance=context.maintenance,
        engine=context.engine,
    )
    window = MainWindow(context)
    qtbot.addWidget(window)

    assert (
        window.statusBar().currentMessage()
        == "Secure secret storage unavailable; secret operations are disabled."
    )
