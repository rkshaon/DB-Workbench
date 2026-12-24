"""Insert-only data synchronization page."""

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
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.data_sync import (
    SyncPreflight,
    SyncProgressEvent,
    SyncResult,
)
from ..domain.profiles import ConnectionProfile
from ..infrastructure.job_service import JobService
from ..infrastructure.profile_service import ProfileService
from ..infrastructure.sync_plan import build_sync_preflight
from .accessibility import describe_widget
from .metadata_worker import MetadataTask
from .sync_worker import SyncTask

_TABLE_HEADERS = ("Transfer", "Table", "Key", "Dependencies", "Status")
_PROGRESS_HEADERS = ("Table", "State", "Read", "Inserted", "Conflicts", "Batches", "Error")


class DataSyncPage(QWidget):
    """Plan and run insert-only source-to-target transfers."""

    def __init__(
        self,
        profiles: ProfileService,
        jobs: JobService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._profiles = profiles
        self._jobs = jobs
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self._preflight: SyncPreflight | None = None
        self._sync_task: SyncTask | None = None

        self._source_combo = QComboBox(self)
        self._target_combo = QComboBox(self)
        self._batch_size = QSpinBox(self)
        self._batch_size.setRange(1, 10_000)
        self._batch_size.setValue(500)
        self._load_button = QPushButton("Load tables", self)
        self._start_button = QPushButton("Start sync", self)
        self._cancel_button = QPushButton("Cancel", self)
        self._start_button.setEnabled(False)
        self._cancel_button.setEnabled(False)
        self._status_label = QLabel("Select source and target profiles.", self)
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
        controls.addWidget(QLabel("Source", self))
        controls.addWidget(self._source_combo, stretch=1)
        controls.addWidget(QLabel("Target", self))
        controls.addWidget(self._target_combo, stretch=1)
        controls.addWidget(QLabel("Batch size", self))
        controls.addWidget(self._batch_size)
        controls.addWidget(self._load_button)
        controls.addWidget(self._start_button)
        controls.addWidget(self._cancel_button)

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self._status_label)
        layout.addWidget(self._tables, stretch=2)
        layout.addWidget(self._progress, stretch=1)
        layout.addWidget(QLabel("Transfer summary", self))
        layout.addWidget(self._summary, stretch=1)

        self._load_button.clicked.connect(self.load_tables)
        self._start_button.clicked.connect(self.start_sync)
        self._cancel_button.clicked.connect(self.cancel_sync)
        self._apply_accessibility()
        self._load_profiles()

    def _apply_accessibility(self) -> None:
        describe_widget(
            self._source_combo, "Source profile", "Read-only source connection profile."
        )
        describe_widget(
            self._target_combo,
            "Target profile",
            "Target connection profile for insert-only writes.",
        )
        describe_widget(self._tables, "Transfer tables", "Select tables to transfer.")
        describe_widget(self._progress, "Transfer progress", "Per-table transfer progress.")
        describe_widget(self._start_button, "Start sync", "Start insert-only synchronization.")
        describe_widget(
            self._cancel_button, "Cancel sync", "Cancel after the current safe batch boundary."
        )

    def load_tables(self) -> None:
        source = self._selected_profile(self._source_combo)
        target = self._selected_profile(self._target_combo)
        if source is None or target is None:
            self._status_label.setText("Select both source and target profiles.")
            return

        self._status_label.setText("Loading transfer tables...")
        self._load_button.setEnabled(False)
        self._start_button.setEnabled(False)
        task = MetadataTask(
            lambda: build_sync_preflight(
                source,
                self._profiles.get_saved_password(source.id),
                target,
                self._profiles.get_saved_password(target.id),
                None,
                self._batch_size.value(),
            )
        )
        task.signals.succeeded.connect(self._show_preflight)
        task.signals.failed.connect(self._show_error)
        task.signals.finished.connect(self._load_finished)
        self._thread_pool.start(task)

    def start_sync(self) -> None:
        source = self._selected_profile(self._source_combo)
        target = self._selected_profile(self._target_combo)
        if source is None or target is None or self._preflight is None:
            self._status_label.setText("Load tables before starting sync.")
            return

        selected = self._selected_table_keys()
        if not selected:
            self._status_label.setText("Select at least one table to transfer.")
            return

        tables = "\n".join(f"- {schema}.{name}" for schema, name in selected)
        answer = QMessageBox.question(
            self,
            "Start insert-only synchronization",
            "Start synchronization into the target below?\n\n"
            f"Target: {target.display_name} [{target.role.value}]\n"
            f"Database: {target.username}@{target.host}:{target.port}/{target.database}\n\n"
            f"Selected tables:\n{tables}\n\n"
            "Rows already present in the target are skipped and never updated.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._progress.setRowCount(0)
        self._summary.clear()
        self._status_label.setText("Synchronization running...")
        self._start_button.setEnabled(False)
        self._cancel_button.setEnabled(True)
        self._sync_task = SyncTask(
            source,
            target,
            selected,
            self._batch_size.value(),
            self._jobs,
        )
        self._sync_task.signals.progress.connect(self._show_progress)
        self._sync_task.signals.succeeded.connect(self._show_result)
        self._sync_task.signals.failed.connect(self._show_error)
        self._sync_task.signals.finished.connect(self._sync_finished)
        self._thread_pool.start(self._sync_task)

    def cancel_sync(self) -> None:
        if self._sync_task is not None:
            self._sync_task.cancel()
            self._status_label.setText("Cancellation requested; waiting for safe batch boundary...")

    def shutdown(self) -> None:
        if self._sync_task is not None:
            self._sync_task.cancel()
        self._thread_pool.clear()
        self._thread_pool.waitForDone(15_000)

    def _load_profiles(self) -> None:
        self._source_combo.blockSignals(True)
        self._target_combo.blockSignals(True)
        self._source_combo.clear()
        self._target_combo.clear()
        for profile in self._profiles.list_profiles():
            label = f"{profile.display_name} [{profile.role.value}]"
            self._source_combo.addItem(label, profile.id)
            self._target_combo.addItem(label, profile.id)
        self._source_combo.blockSignals(False)
        self._target_combo.blockSignals(False)
        self._load_button.setEnabled(self._source_combo.count() > 0)

    def _selected_profile(self, combo: QComboBox) -> ConnectionProfile | None:
        profile_id = combo.currentData()
        if profile_id is None:
            return None
        try:
            return self._profiles.get_profile(str(profile_id))
        except LookupError:
            return None

    def _selected_table_keys(self) -> tuple[tuple[str, str], ...]:
        return (
            tuple(
                (spec.schema, spec.name)
                for spec in self._preflight.ordered_tables
                if self._table_checked(spec.schema, spec.name)
            )
            if self._preflight is not None
            else ()
        )

    def _table_checked(self, schema: str, name: str) -> bool:
        for row in range(self._tables.rowCount()):
            item = self._tables.item(row, 1)
            check_item = self._tables.item(row, 0)
            if (
                item is not None
                and check_item is not None
                and item.data(Qt.ItemDataRole.UserRole) == (schema, name)
            ):
                return check_item.checkState() == Qt.CheckState.Checked
        return False

    def _show_preflight(self, result: object) -> None:
        if not isinstance(result, SyncPreflight):
            self._show_error("Unexpected preflight result")
            return

        self._preflight = result
        self._tables.setRowCount(0)
        for spec in result.ordered_tables:
            row = self._tables.rowCount()
            self._tables.insertRow(row)
            transfer = QTableWidgetItem()
            transfer.setFlags(
                transfer.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
            )
            transfer.setCheckState(Qt.CheckState.Checked)
            self._tables.setItem(row, 0, transfer)
            table_item = QTableWidgetItem(spec.object_path)
            table_item.setData(Qt.ItemDataRole.UserRole, (spec.schema, spec.name))
            self._tables.setItem(row, 1, table_item)
            self._tables.setItem(row, 2, QTableWidgetItem(", ".join(spec.key_columns)))
            self._tables.setItem(
                row,
                3,
                QTableWidgetItem(
                    ", ".join(f"{schema}.{name}" for schema, name in spec.dependencies) or "—"
                ),
            )
            self._tables.setItem(row, 4, QTableWidgetItem("supported"))

        for table in result.unsupported_tables:
            row = self._tables.rowCount()
            self._tables.insertRow(row)
            self._tables.setItem(row, 0, QTableWidgetItem())
            table_item = QTableWidgetItem(table.object_path)
            table_item.setData(Qt.ItemDataRole.UserRole, (table.schema, table.name))
            self._tables.setItem(row, 1, table_item)
            self._tables.setItem(row, 2, QTableWidgetItem("—"))
            self._tables.setItem(row, 3, QTableWidgetItem("—"))
            self._tables.setItem(row, 4, QTableWidgetItem(f"unsupported: {table.reason}"))

        self._summary.setPlainText("\n".join(result.warnings) or "No transfer warnings.")
        self._start_button.setEnabled(bool(result.ordered_tables))
        self._status_label.setText(
            f"Loaded {len(result.ordered_tables)} supported and "
            f"{len(result.unsupported_tables)} unsupported tables."
        )

    def _show_progress(self, event: object) -> None:
        if not isinstance(event, SyncProgressEvent):
            return

        progress = event.table
        row = self._find_progress_row(progress.object_path)
        if row is None:
            row = self._progress.rowCount()
            self._progress.insertRow(row)
            self._progress.setItem(row, 0, QTableWidgetItem(progress.object_path))

        values = (
            progress.state.value,
            str(progress.rows_read),
            str(progress.rows_inserted),
            str(progress.conflicts_skipped),
            str(progress.batches_committed),
            progress.error or "",
        )
        for column, value in enumerate(values, start=1):
            self._progress.setItem(row, column, QTableWidgetItem(value))

    def _find_progress_row(self, object_path: str) -> int | None:
        for row in range(self._progress.rowCount()):
            item = self._progress.item(row, 0)
            if item is not None and item.text() == object_path:
                return row
        return None

    def _show_result(self, result: object) -> None:
        if not isinstance(result, SyncResult):
            self._show_error("Unexpected transfer result")
            return

        if result.cancelled:
            self._status_label.setText("Synchronization cancelled at a safe batch boundary.")
        elif result.ok:
            self._status_label.setText(
                f"Synchronization completed: {result.committed_rows} inserted, "
                f"{result.skipped_conflicts} conflicts skipped."
            )
        else:
            self._status_label.setText(result.error or "Synchronization failed.")

        self._summary.setPlainText(
            "\n".join(
                (
                    f"Started: {result.started_at:%Y-%m-%d %H:%M:%S %Z}",
                    f"Finished: {result.finished_at:%Y-%m-%d %H:%M:%S %Z}",
                    f"Inserted rows: {result.committed_rows}",
                    f"Skipped conflicts: {result.skipped_conflicts}",
                    f"Cancelled: {'yes' if result.cancelled else 'no'}",
                    f"Error: {result.error or 'none'}",
                )
            )
        )

    def _show_error(self, error: str) -> None:
        self._status_label.setText(error)
        self._summary.setPlainText(error)

    def _load_finished(self) -> None:
        self._load_button.setEnabled(self._source_combo.count() > 0)

    def _sync_finished(self) -> None:
        self._sync_task = None
        self._cancel_button.setEnabled(False)
        self._start_button.setEnabled(self._preflight is not None)
