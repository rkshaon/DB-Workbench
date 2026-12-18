"""Minimal main window for the desktop shell."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLabel, QMainWindow, QMessageBox, QVBoxLayout, QWidget

from ..config import APP_DISPLAY_NAME, APP_VERSION

if TYPE_CHECKING:
    from ..app import AppContext


class MainWindow(QMainWindow):
    """Application shell showing startup state and navigation placeholders."""

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context

        self.setWindowTitle(f"{APP_DISPLAY_NAME} {APP_VERSION}")
        self.resize(900, 600)
        self._build_central_widget()
        self._build_menu()
        self._build_status()

    def _build_central_widget(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)

        title = QLabel(f"{APP_DISPLAY_NAME} {APP_VERSION}", central)
        description = QLabel("Desktop foundation ready.", central)
        secret_storage = QLabel(self._secret_storage_text(), central)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(secret_storage)
        layout.addStretch(1)

        self.setCentralWidget(central)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        exit_action = QAction("&Exit", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self._exit)
        file_menu.addAction(exit_action)

        help_menu = self.menuBar().addMenu("&Help")
        about_action = QAction("&About", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _build_status(self) -> None:
        status_bar = self.statusBar()
        if self._context.secret_store.is_available():
            status_bar.showMessage("Ready")
        else:
            status_bar.showMessage(
                "Secure secret storage unavailable; secret operations are disabled."
            )

    def _secret_storage_text(self) -> str:
        if self._context.secret_store.is_available():
            return "Secret storage: available"
        return "Secret storage: unavailable — secret operations are disabled"

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_DISPLAY_NAME}",
            f"{APP_DISPLAY_NAME} {APP_VERSION}\n\nLocal PostgreSQL workbench desktop foundation.",
        )

    def _exit(self) -> None:
        self.close()
