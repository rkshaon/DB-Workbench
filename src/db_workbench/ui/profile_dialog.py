"""Dialog for creating and editing connection profiles."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..domain.profiles import (
    ALLOWED_SSLMODES,
    ConnectionProfile,
    ProfileInput,
    ProfileRole,
    validate_profile_input,
)

_SSLMODE_ORDER = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")


class ProfileDialog(QDialog):
    """Collect non-secret profile fields and an optional password."""

    def __init__(
        self,
        profile: ConnectionProfile | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._profile = profile
        self.setWindowTitle("Edit connection profile" if profile else "Add connection profile")

        self._display_name = QLineEdit(self)
        self._host = QLineEdit(self)
        self._port = QSpinBox(self)
        self._port.setRange(1, 65535)
        self._port.setValue(5432)
        self._database = QLineEdit(self)
        self._username = QLineEdit(self)
        self._role = QComboBox(self)
        self._role.addItem("Source (read-only source)", ProfileRole.SOURCE)
        self._role.addItem("Target", ProfileRole.TARGET)
        self._sslmode = QComboBox(self)
        self._sslmode.addItems([mode for mode in _SSLMODE_ORDER if mode in ALLOWED_SSLMODES])
        self._password = QLineEdit(self)
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        self._password.setPlaceholderText("Leave blank to keep the existing password")

        form = QFormLayout()
        form.addRow("Display name", self._display_name)
        form.addRow("Host", self._host)
        form.addRow("Port", self._port)
        form.addRow("Database", self._database)
        form.addRow("Username", self._username)
        form.addRow("Role", self._role)
        form.addRow("SSL mode", self._sslmode)
        form.addRow("Password", self._password)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        if profile is not None:
            self._display_name.setText(profile.display_name)
            self._host.setText(profile.host)
            self._port.setValue(profile.port)
            self._database.setText(profile.database)
            self._username.setText(profile.username)
            self._role.setCurrentIndex(0 if profile.role is ProfileRole.SOURCE else 1)
            self._sslmode.setCurrentText(profile.sslmode)

    def profile_input(self) -> ProfileInput:
        password = self._password.text()
        role = self._role.currentData()
        return ProfileInput(
            display_name=self._display_name.text(),
            host=self._host.text(),
            port=self._port.value(),
            database=self._database.text(),
            username=self._username.text(),
            role=role if isinstance(role, ProfileRole) else ProfileRole.TARGET,
            sslmode=self._sslmode.currentText(),
            password=password if password else None,
        )

    def _accept(self) -> None:
        try:
            validate_profile_input(self.profile_input())
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid profile", str(exc))
            return
        self.accept()
