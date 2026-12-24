"""Minimal main window for the desktop shell."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import QLabel, QMainWindow, QMessageBox, QTabWidget, QVBoxLayout, QWidget

from ..config import APP_DISPLAY_NAME, APP_VERSION
from .data_sync_page import DataSyncPage
from .jobs_page import JobsPage
from .maintenance_page import MaintenancePage
from .metadata_page import MetadataPage
from .profiles_page import ProfilesPage
from .schema_comparison_page import SchemaComparisonPage

if TYPE_CHECKING:
    from ..app import AppContext


class MainWindow(QMainWindow):
    """Application shell hosting profile and metadata workspaces."""

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._context = context

        self.setWindowTitle(f"{APP_DISPLAY_NAME} {APP_VERSION}")
        self.resize(1280, 820)
        self._profiles_page = ProfilesPage(context.profiles, self)
        self._metadata_page = MetadataPage(context.profiles, self)
        self._schema_comparison_page = SchemaComparisonPage(context.profiles, self)
        self._data_sync_page = DataSyncPage(context.profiles, context.jobs, self)
        self._jobs_page = JobsPage(context.jobs, self)
        self._maintenance_page = MaintenancePage(context.maintenance, context.profiles, self)
        self._build_central_widget()
        self._build_menu()
        self._build_status()

    def _build_central_widget(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)

        title = QLabel(f"{APP_DISPLAY_NAME} {APP_VERSION}", central)
        secret_storage = QLabel(self._secret_storage_text(), central)

        workspace = QTabWidget(central)
        workspace.addTab(self._profiles_page, "Connection profiles")
        workspace.addTab(self._metadata_page, "Metadata explorer")
        workspace.addTab(self._schema_comparison_page, "Schema comparison")
        workspace.addTab(self._data_sync_page, "Data sync")
        workspace.addTab(self._jobs_page, "Jobs")
        workspace.addTab(self._maintenance_page, "Maintenance")

        layout.addWidget(title)
        layout.addWidget(secret_storage)
        layout.addWidget(workspace, stretch=1)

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

    def closeEvent(self, event: QCloseEvent) -> None:
        self._profiles_page.shutdown()
        self._metadata_page.shutdown()
        self._schema_comparison_page.shutdown()
        self._data_sync_page.shutdown()
        self._jobs_page.shutdown()
        self._maintenance_page.shutdown()
        super().closeEvent(event)

    def _exit(self) -> None:
        self.close()
