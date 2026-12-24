"""Persistent transfer-job history and recovery page."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.data_sync import SyncProgressEvent, SyncResult
from ..domain.jobs import TransferJob
from ..infrastructure.job_service import JobService
from .sync_worker import ResumeTask

_JOB_HEADERS = (
    "Job",
    "Status",
    "Source",
    "Target",
    "Created",
    "Finished",
    "Inserted",
    "Conflicts",
    "Error",
)
_PROGRESS_HEADERS = (
    "Table",
    "State",
    "Read",
    "Inserted",
    "Conflicts",
    "Batches",
    "Cursor",
    "Error",
)


class JobsPage(QWidget):
    """Show persistent transfer jobs and resume safe partial work."""

    def __init__(self, jobs: JobService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self._resume_task: ResumeTask | None = None

        self._refresh_button = QPushButton("Refresh", self)
        self._resume_button = QPushButton("Resume selected", self)
        self._cancel_button = QPushButton("Cancel", self)
        self._resume_button.setEnabled(False)
        self._cancel_button.setEnabled(False)
        self._status_label = QLabel("Persistent transfer jobs", self)

        self._job_table = QTableWidget(0, len(_JOB_HEADERS), self)
        self._job_table.setHorizontalHeaderLabels(list(_JOB_HEADERS))
        self._job_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._job_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._job_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._job_table.itemSelectionChanged.connect(self._update_buttons)

        self._progress_table = QTableWidget(0, len(_PROGRESS_HEADERS), self)
        self._progress_table.setHorizontalHeaderLabels(list(_PROGRESS_HEADERS))
        self._progress_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        controls = QHBoxLayout()
        controls.addWidget(self._refresh_button)
        controls.addWidget(self._resume_button)
        controls.addWidget(self._cancel_button)
        controls.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addWidget(self._status_label)
        layout.addLayout(controls)
        layout.addWidget(self._job_table, stretch=2)
        layout.addWidget(QLabel("Per-table progress", self))
        layout.addWidget(self._progress_table, stretch=1)

        self._refresh_button.clicked.connect(self.refresh)
        self._resume_button.clicked.connect(self.resume_selected)
        self._cancel_button.clicked.connect(self.cancel_resume)
        self.refresh()

    def refresh(self) -> None:
        jobs = self._jobs.list_jobs()
        self._job_table.setRowCount(len(jobs))

        for row, job in enumerate(jobs):
            values = (
                job.id,
                job.status.value,
                job.source_label,
                job.target_label,
                f"{job.created_at:%Y-%m-%d %H:%M:%S}",
                f"{job.finished_at:%Y-%m-%d %H:%M:%S}" if job.finished_at else "—",
                str(job.committed_rows),
                str(job.skipped_conflicts),
                job.error or "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, job.id)
                self._job_table.setItem(row, column, item)

        self._update_buttons()
        self._load_progress_for_selection()

    def resume_selected(self) -> None:
        job = self._selected_job()
        if job is None or not job.can_resume:
            return

        answer = QMessageBox.question(
            self,
            "Resume transfer job",
            f"Resume job {job.id}?\n\n"
            f"Target: {job.target_label}\n\n"
            "Existing target rows are skipped and never updated.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._status_label.setText(f"Resuming job {job.id}...")
        self._resume_button.setEnabled(False)
        self._cancel_button.setEnabled(True)
        self._resume_task = ResumeTask(job.id, self._jobs)
        self._resume_task.signals.progress.connect(self._show_progress)
        self._resume_task.signals.succeeded.connect(self._show_result)
        self._resume_task.signals.failed.connect(self._show_error)
        self._resume_task.signals.finished.connect(self._resume_finished)
        self._thread_pool.start(self._resume_task)

    def cancel_resume(self) -> None:
        if self._resume_task is not None:
            self._resume_task.cancel()
            self._status_label.setText("Cancellation requested; waiting for safe batch boundary...")

    def shutdown(self) -> None:
        if self._resume_task is not None:
            self._resume_task.cancel()
        self._thread_pool.clear()
        self._thread_pool.waitForDone(15_000)

    def _selected_job(self) -> TransferJob | None:
        selected = self._job_table.selectedItems()
        if not selected:
            return None
        job_id = selected[0].data(Qt.ItemDataRole.UserRole)
        try:
            return self._jobs.get_job(str(job_id))
        except LookupError:
            return None

    def _update_buttons(self) -> None:
        job = self._selected_job()
        self._resume_button.setEnabled(job is not None and job.can_resume)

    def _load_progress_for_selection(self) -> None:
        job = self._selected_job()
        self._progress_table.setRowCount(0)
        if job is None:
            return

        progress = self._jobs.list_progress(job.id)
        self._progress_table.setRowCount(len(progress))
        for row, table in enumerate(progress):
            values = (
                table.object_path,
                table.state.value,
                str(table.rows_read),
                str(table.rows_inserted),
                str(table.conflicts_skipped),
                str(table.batches_committed),
                "yes" if table.last_committed_key is not None else "no",
                table.error or "",
            )
            for column, value in enumerate(values):
                self._progress_table.setItem(row, column, QTableWidgetItem(value))

    def _show_progress(self, event: object) -> None:
        if isinstance(event, SyncProgressEvent):
            self._status_label.setText(
                f"{event.table.object_path}: {event.table.state.value} "
                f"({event.completed_tables}/{event.total_tables} tables complete)"
            )
            self._load_progress_for_selection()

    def _show_result(self, result: object) -> None:
        if not isinstance(result, SyncResult):
            self._show_error("Unexpected resume result")
            return

        if result.cancelled:
            self._status_label.setText("Resume cancelled at a safe batch boundary.")
        elif result.ok:
            self._status_label.setText(
                f"Resume completed: {result.committed_rows} inserted, "
                f"{result.skipped_conflicts} conflicts skipped."
            )
        else:
            self._status_label.setText(result.error or "Resume failed.")
        self.refresh()

    def _show_error(self, error: str) -> None:
        self._status_label.setText(error)

    def _resume_finished(self) -> None:
        self._resume_task = None
        self._cancel_button.setEnabled(False)
        self._update_buttons()
        self.refresh()
