"""Approved maintenance operations page."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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

from ..domain.maintenance import (
    MaintenanceOperation,
    MaintenancePreview,
    MaintenanceResult,
    MaintenanceTableResult,
)
from ..domain.profiles import ConnectionProfile
from ..infrastructure.maintenance_service import MaintenanceService
from ..infrastructure.profile_service import ProfileService
from .accessibility import describe_widget
from .maintenance_worker import MaintenanceTask
from .metadata_worker import MetadataTask

_TABLE_HEADERS = ("Run", "Table", "Size", "Live rows", "Dead rows", "Last analyze", "Last vacuum")
_PROGRESS_HEADERS = ("Table", "Completed", "Error")


class MaintenancePage(QWidget):
    """Preview and execute approved ANALYZE/VACUUM operations."""

    def __init__(
        self,
        service: MaintenanceService,
        profiles: ProfileService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._profiles = profiles
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self._task: MaintenanceTask | None = None
        self._preview: MaintenancePreview | None = None

        self._target_combo = QComboBox(self)
        self._operation_combo = QComboBox(self)
        self._operation_combo.addItem("ANALYZE (statistics)", MaintenanceOperation.ANALYZE)
        self._operation_combo.addItem("VACUUM (cleanup)", MaintenanceOperation.VACUUM)
        self._load_button = QPushButton("Load tables", self)
        self._start_button = QPushButton("Run maintenance", self)
        self._cancel_button = QPushButton("Cancel", self)
        self._start_button.setEnabled(False)
        self._cancel_button.setEnabled(False)
        self._status_label = QLabel("Select a target profile.", self)
        self._summary = QPlainTextEdit(self)
        self._summary.setReadOnly(True)

        self._tables = QTableWidget(0, len(_TABLE_HEADERS), self)
        self._tables.setHorizontalHeaderLabels(list(_TABLE_HEADERS))
        self._tables.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tables.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self._progress = QTableWidget(0, len(_PROGRESS_HEADERS), self)
        self._progress.setHorizontalHeaderLabels(list(_PROGRESS_HEADERS))
        self._progress.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Target", self))
        controls.addWidget(self._target_combo, stretch=1)
        controls.addWidget(QLabel("Operation", self))
        controls.addWidget(self._operation_combo, stretch=1)
        controls.addWidget(self._load_button)
        controls.addWidget(self._start_button)
        controls.addWidget(self._cancel_button)

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self._status_label)
        layout.addWidget(self._tables, stretch=2)
        layout.addWidget(self._progress, stretch=1)
        layout.addWidget(QLabel("Preview / audit summary", self))
        layout.addWidget(self._summary, stretch=1)

        self._load_button.clicked.connect(self.load_tables)
        self._start_button.clicked.connect(self.run_maintenance)
        self._cancel_button.clicked.connect(self.cancel_maintenance)
        self._apply_accessibility()
        self._load_profiles()

    def _apply_accessibility(self) -> None:
        describe_widget(self._target_combo, "Maintenance target", "Target connection profile.")
        describe_widget(
            self._operation_combo, "Maintenance operation", "Approved ANALYZE or VACUUM operation."
        )
        describe_widget(
            self._tables, "Maintenance tables", "Select tables for the approved operation."
        )
        describe_widget(self._progress, "Maintenance progress", "Per-table maintenance progress.")
        describe_widget(
            self._start_button, "Run maintenance", "Run the selected approved operation."
        )
        describe_widget(
            self._cancel_button, "Cancel maintenance", "Cancel after the current safe boundary."
        )

    def load_tables(self) -> None:
        target = self._selected_target()
        if target is None:
            self._status_label.setText("Select a target profile.")
            return

        self._status_label.setText("Loading maintenance tables...")
        self._load_button.setEnabled(False)
        self._start_button.setEnabled(False)
        task = MetadataTask(lambda: self._service.discover_tables(target))
        task.signals.succeeded.connect(self._show_tables)
        task.signals.failed.connect(self._show_error)
        task.signals.finished.connect(self._load_finished)
        self._thread_pool.start(task)

    def run_maintenance(self) -> None:
        target = self._selected_target()
        operation = self._selected_operation()
        selected = self._selected_tables()
        if target is None or operation is None or not selected:
            self._status_label.setText("Select a target, operation, and at least one table.")
            return

        tables = "\n".join(f"- {schema}.{name}" for schema, name in selected)
        warning = (
            "\n\nVACUUM may consume significant I/O and block conflicting DDL while running."
            if operation is MaintenanceOperation.VACUUM
            else ""
        )
        answer = QMessageBox.question(
            self,
            "Confirm maintenance",
            f"Run {operation.value.upper()} on the target below?\n\n"
            f"Target: {target.display_name} [{target.role.value}]\n"
            f"Database: {target.username}@{target.host}:{target.port}/{target.database}\n\n"
            f"Tables:\n{tables}{warning}",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._progress.setRowCount(0)
        self._summary.clear()
        self._status_label.setText("Maintenance running...")
        self._start_button.setEnabled(False)
        self._cancel_button.setEnabled(True)
        self._task = MaintenanceTask(target, operation, selected, self._service)
        self._task.signals.progress.connect(self._show_progress)
        self._task.signals.succeeded.connect(self._show_result)
        self._task.signals.failed.connect(self._show_error)
        self._task.signals.finished.connect(self._run_finished)
        self._thread_pool.start(self._task)

    def cancel_maintenance(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._status_label.setText("Cancellation requested; waiting for safe boundary...")

    def shutdown(self) -> None:
        if self._task is not None:
            self._task.cancel()
        self._thread_pool.clear()
        self._thread_pool.waitForDone(15_000)

    def _load_profiles(self) -> None:
        self._target_combo.clear()
        for profile in self._profiles.list_profiles():
            if profile.role.value == "target":
                self._target_combo.addItem(
                    f"{profile.display_name} [{profile.role.value}]",
                    profile.id,
                )
        self._load_button.setEnabled(self._target_combo.count() > 0)

    def _selected_target(self) -> ConnectionProfile | None:
        profile_id = self._target_combo.currentData()
        if profile_id is None:
            return None
        try:
            return self._profiles.get_profile(str(profile_id))
        except LookupError:
            return None

    def _selected_operation(self) -> MaintenanceOperation | None:
        operation = self._operation_combo.currentData()
        return operation if isinstance(operation, MaintenanceOperation) else None

    def _selected_tables(self) -> tuple[tuple[str, str], ...]:
        selected = []
        for row in range(self._tables.rowCount()):
            check_item = self._tables.item(row, 0)
            table_item = self._tables.item(row, 1)
            if (
                check_item is not None
                and table_item is not None
                and check_item.checkState() == Qt.CheckState.Checked
            ):
                key = table_item.data(Qt.ItemDataRole.UserRole)
                if isinstance(key, tuple) and len(key) == 2:
                    selected.append((str(key[0]), str(key[1])))
        return tuple(selected)

    def _show_tables(self, result: object) -> None:
        if not isinstance(result, tuple):
            self._show_error("Unexpected maintenance table result")
            return

        self._tables.setRowCount(len(result))
        for row, table in enumerate(result):
            check_item = QTableWidgetItem()
            check_item.setFlags(
                check_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
            )
            check_item.setCheckState(Qt.CheckState.Checked)
            self._tables.setItem(row, 0, check_item)
            table_item = QTableWidgetItem(table.object_path)
            table_item.setData(Qt.ItemDataRole.UserRole, (table.schema, table.name))
            self._tables.setItem(row, 1, table_item)
            self._tables.setItem(row, 2, QTableWidgetItem(_format_bytes(table.size_bytes)))
            self._tables.setItem(row, 3, QTableWidgetItem(str(table.live_rows or 0)))
            self._tables.setItem(row, 4, QTableWidgetItem(str(table.dead_rows or 0)))
            self._tables.setItem(row, 5, QTableWidgetItem(_datetime_text(table.last_analyze)))
            self._tables.setItem(row, 6, QTableWidgetItem(_datetime_text(table.last_vacuum)))

        self._start_button.setEnabled(bool(result))
        self._status_label.setText(f"Loaded {len(result)} maintenance table(s).")

    def _show_progress(self, result: object) -> None:
        if not isinstance(result, MaintenanceTableResult):
            return

        row = self._progress.rowCount()
        self._progress.insertRow(row)
        self._progress.setItem(row, 0, QTableWidgetItem(result.object_path))
        self._progress.setItem(row, 1, QTableWidgetItem("yes" if result.completed else "no"))
        self._progress.setItem(row, 2, QTableWidgetItem(result.error or ""))

    def _show_result(self, result: object) -> None:
        if not isinstance(result, MaintenanceResult):
            self._show_error("Unexpected maintenance result")
            return

        if result.cancelled:
            self._status_label.setText("Maintenance cancelled at a safe boundary.")
        elif result.ok:
            self._status_label.setText(f"Maintenance completed: {result.completed_count} table(s).")
        else:
            self._status_label.setText(result.error or "Maintenance failed.")

        self._summary.setPlainText(
            "\n".join(
                (
                    f"Operation: {result.operation.value}",
                    f"Started: {result.started_at:%Y-%m-%d %H:%M:%S %Z}",
                    f"Finished: {result.finished_at:%Y-%m-%d %H:%M:%S %Z}",
                    f"Completed tables: {result.completed_count}",
                    f"Cancelled: {'yes' if result.cancelled else 'no'}",
                    f"Error: {result.error or 'none'}",
                )
            )
        )

    def _show_error(self, error: str) -> None:
        self._status_label.setText(error)
        self._summary.setPlainText(error)

    def _load_finished(self) -> None:
        self._load_button.setEnabled(self._target_combo.count() > 0)

    def _run_finished(self) -> None:
        self._task = None
        self._cancel_button.setEnabled(False)
        self._start_button.setEnabled(self._tables.rowCount() > 0)


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "—"
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TiB"


def _datetime_text(value: object) -> str:
    return f"{value:%Y-%m-%d %H:%M:%S}" if hasattr(value, "strftime") else "—"
