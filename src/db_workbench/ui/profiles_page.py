"""Connection profile management page."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.profiles import ConnectionProfile, ProfileNotFoundError
from ..infrastructure.postgres import ConnectionTestResult
from ..infrastructure.profile_service import ProfileService
from ..infrastructure.secrets import SecretStoreError
from .connection_test_worker import ConnectionTestTask
from .profile_dialog import ProfileDialog

_COLUMNS = (
    "Name",
    "Role",
    "Host",
    "Port",
    "Database",
    "Username",
    "SSL",
    "Saved password",
)


class ProfilesPage(QWidget):
    """List, edit, delete, and test connection profiles."""

    def __init__(self, profiles: ProfileService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._profiles = profiles
        self._profile_by_id: dict[str, ConnectionProfile] = {}
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)

        self._table = QTableWidget(0, len(_COLUMNS), self)
        self._table.setHorizontalHeaderLabels(list(_COLUMNS))
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.itemSelectionChanged.connect(self._update_buttons)

        self._add_button = QPushButton("Add", self)
        self._edit_button = QPushButton("Edit", self)
        self._delete_button = QPushButton("Delete", self)
        self._test_button = QPushButton("Test connection", self)
        self._add_button.clicked.connect(self._add_profile)
        self._edit_button.clicked.connect(self._edit_profile)
        self._delete_button.clicked.connect(self._delete_profile)
        self._test_button.clicked.connect(self._test_connection)

        button_row = QHBoxLayout()
        button_row.addWidget(self._add_button)
        button_row.addWidget(self._edit_button)
        button_row.addWidget(self._delete_button)
        button_row.addWidget(self._test_button)
        button_row.addStretch(1)

        identity_group = QGroupBox("Connection identity", self)
        identity_layout = QVBoxLayout(identity_group)
        self._identity_text = QPlainTextEdit(identity_group)
        self._identity_text.setReadOnly(True)
        identity_layout.addWidget(self._identity_text)

        permissions_group = QGroupBox("Permission diagnostics", self)
        permissions_layout = QVBoxLayout(permissions_group)
        self._permissions_text = QPlainTextEdit(permissions_group)
        self._permissions_text.setReadOnly(True)
        permissions_layout.addWidget(self._permissions_text)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Connection profiles", self))
        layout.addLayout(button_row)
        layout.addWidget(self._table, stretch=2)
        layout.addWidget(identity_group, stretch=1)
        layout.addWidget(permissions_group, stretch=1)

        self.refresh()

    def refresh(self) -> None:
        profiles = self._profiles.list_profiles()
        self._profile_by_id = {profile.id: profile for profile in profiles}
        self._table.setRowCount(len(profiles))

        for row, profile in enumerate(profiles):
            values = (
                profile.display_name,
                profile.role.value,
                profile.host,
                str(profile.port),
                profile.database,
                profile.username,
                profile.sslmode,
                "Yes" if profile.has_saved_secret else "No",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, profile.id)
                self._table.setItem(row, column, item)

        self._update_buttons()

    def shutdown(self) -> None:
        self._thread_pool.clear()
        self._thread_pool.waitForDone(15_000)

    def _selected_profile(self) -> ConnectionProfile | None:
        selected = self._table.selectedItems()
        if not selected:
            return None
        profile_id = selected[0].data(Qt.ItemDataRole.UserRole)
        return self._profile_by_id.get(str(profile_id))

    def _update_buttons(self) -> None:
        has_selection = self._selected_profile() is not None
        self._edit_button.setEnabled(has_selection)
        self._delete_button.setEnabled(has_selection)
        self._test_button.setEnabled(has_selection)

    def _add_profile(self) -> None:
        dialog = ProfileDialog(parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            self._profiles.create_profile(dialog.profile_input())
        except (ValueError, SecretStoreError) as exc:
            QMessageBox.warning(self, "Unable to save profile", str(exc))
            return
        self.refresh()

    def _edit_profile(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return

        dialog = ProfileDialog(profile=profile, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            self._profiles.update_profile(profile.id, dialog.profile_input())
        except (ValueError, SecretStoreError, ProfileNotFoundError) as exc:
            QMessageBox.warning(self, "Unable to update profile", str(exc))
            return
        self.refresh()

    def _delete_profile(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return

        answer = QMessageBox.question(
            self,
            "Delete connection profile",
            f"Delete profile '{profile.display_name}'?\n\n"
            "The saved password will be removed from the keyring.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self._profiles.delete_profile(profile.id)
        except (ProfileNotFoundError, SecretStoreError) as exc:
            QMessageBox.warning(self, "Unable to delete profile", str(exc))
            return
        self.refresh()

    def _test_connection(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return

        self._identity_text.setPlainText(f"Testing connection to {profile.display_name}...")
        self._permissions_text.clear()
        self._test_button.setEnabled(False)

        task = ConnectionTestTask(profile, self._profiles)
        task.signals.result_ready.connect(self._show_test_result)
        task.signals.failed.connect(self._show_test_error)
        task.signals.finished.connect(self._update_buttons)
        self._thread_pool.start(task)

    def _show_test_result(self, result: object) -> None:
        if not isinstance(result, ConnectionTestResult):
            self._show_test_error("Unexpected connection test result")
            return

        identity = result.identity
        permissions = result.permissions
        if identity is None or permissions is None:
            self._show_test_error("Connection test returned no diagnostics")
            return

        address = identity.server_address or "local socket"
        if identity.server_port is not None:
            address = f"{address}:{identity.server_port}"

        self._identity_text.setPlainText(
            "\n".join(
                (
                    f"Current user: {identity.current_user}",
                    f"Session user: {identity.session_user}",
                    f"Database: {identity.current_database}",
                    f"Server: {identity.server_version}",
                    f"Address: {address}",
                    f"Read-only transaction: {'yes' if identity.transaction_read_only else 'no'}",
                )
            )
        )

        permission_lines = [
            f"Role: {permissions.role}",
            f"CONNECT: {'yes' if permissions.can_connect else 'no'}",
            f"CREATE schema: {'yes' if permissions.can_create_schema else 'no'}",
        ]
        if permissions.warnings:
            permission_lines.extend(("Warnings:", *permissions.warnings))
        self._permissions_text.setPlainText("\n".join(permission_lines))

    def _show_test_error(self, error: str) -> None:
        self._identity_text.clear()
        self._permissions_text.setPlainText(error)
