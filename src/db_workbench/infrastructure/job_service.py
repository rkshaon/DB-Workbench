"""Persistent transfer-job orchestration."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime

from ..domain.data_sync import SyncProgressEvent, SyncResult, TableSyncProgress, TableSyncState
from ..domain.jobs import (
    JobState,
    JobStateError,
    TableJobProgress,
    TransferJob,
    new_job_id,
)
from ..domain.profiles import ConnectionProfile
from ..logging_setup import redact
from .job_repository import JobRepository
from .profile_service import ProfileService
from .sync_engine import run_transfer

ProgressCallback = Callable[[SyncProgressEvent], None]
TransferRunner = Callable[..., SyncResult]


class JobService:
    """Create, persist, resume, and finalize transfer jobs."""

    def __init__(
        self,
        repository: JobRepository,
        profiles: ProfileService,
        runner: TransferRunner = run_transfer,
    ) -> None:
        self._repository = repository
        self._profiles = profiles
        self._runner = runner

    def mark_interrupted_jobs(self) -> int:
        return self._repository.mark_interrupted_running()

    def list_jobs(self) -> list[TransferJob]:
        return self._repository.list_jobs()

    def get_job(self, job_id: str) -> TransferJob:
        return self._repository.get_job(job_id)

    def list_progress(self, job_id: str) -> list[TableJobProgress]:
        return self._repository.list_table_progress(job_id)

    def start_job(
        self,
        source: ConnectionProfile,
        target: ConnectionProfile,
        selected_tables: tuple[tuple[str, str], ...],
        batch_size: int,
        cancel_event: threading.Event | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> tuple[TransferJob, SyncResult]:
        job = TransferJob(
            id=new_job_id(),
            source_profile_id=source.id,
            target_profile_id=target.id,
            source_label=f"{source.display_name} [{source.role.value}]",
            target_label=f"{target.display_name} [{target.role.value}]",
            selected_tables=selected_tables,
            batch_size=batch_size,
            status=JobState.QUEUED,
            created_at=datetime.now(UTC),
            started_at=None,
            finished_at=None,
            error=None,
            committed_rows=0,
            skipped_conflicts=0,
        )
        self._repository.create_job(job)
        return self._run_job(
            job,
            source,
            self._profiles.get_saved_password(source.id),
            target,
            self._profiles.get_saved_password(target.id),
            selected_tables,
            batch_size,
            cancel_event,
            progress_callback,
            resume_progress=None,
        )

    def resume_job(
        self,
        job_id: str,
        cancel_event: threading.Event | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> tuple[TransferJob, SyncResult]:
        job = self._repository.get_job(job_id)
        if not job.can_resume:
            raise JobStateError(f"Job {job_id} cannot be resumed from {job.status.value}")

        source = self._profiles.get_profile(job.source_profile_id)
        target = self._profiles.get_profile(job.target_profile_id)
        source_password = self._profiles.get_saved_password(job.source_profile_id)
        target_password = self._profiles.get_saved_password(job.target_profile_id)
        resume_progress = {
            (progress.schema, progress.name): TableSyncProgress(
                schema=progress.schema,
                name=progress.name,
                state=progress.state,
                rows_read=progress.rows_read,
                rows_inserted=progress.rows_inserted,
                conflicts_skipped=progress.conflicts_skipped,
                batches_committed=progress.batches_committed,
                error=progress.error,
                last_committed_key=progress.last_committed_key,
            )
            for progress in self._repository.list_table_progress(job_id)
        }
        self._repository.reset_for_resume(job_id)
        return self._run_job(
            self._repository.get_job(job_id),
            source,
            source_password,
            target,
            target_password,
            job.selected_tables,
            job.batch_size,
            cancel_event,
            progress_callback,
            resume_progress=resume_progress,
        )

    def _run_job(
        self,
        job: TransferJob,
        source: ConnectionProfile,
        source_password: str | None,
        target: ConnectionProfile,
        target_password: str | None,
        selected_tables: tuple[tuple[str, str], ...],
        batch_size: int,
        cancel_event: threading.Event | None,
        progress_callback: ProgressCallback | None,
        resume_progress: dict[tuple[str, str], TableSyncProgress] | None,
    ) -> tuple[TransferJob, SyncResult]:
        self._repository.mark_running(job.id)

        def persist(event: SyncProgressEvent) -> None:
            self._repository.upsert_table_progress(
                TableJobProgress(
                    job_id=job.id,
                    schema=event.table.schema,
                    name=event.table.name,
                    state=event.table.state,
                    last_committed_key=event.table.last_committed_key,
                    rows_read=event.table.rows_read,
                    rows_inserted=event.table.rows_inserted,
                    conflicts_skipped=event.table.conflicts_skipped,
                    batches_committed=event.table.batches_committed,
                    error=event.table.error,
                    updated_at=datetime.now(UTC),
                )
            )
            if progress_callback is not None:
                progress_callback(event)

        try:
            result = self._runner(
                source,
                source_password,
                target,
                target_password,
                selected_tables,
                batch_size=batch_size,
                cancel_event=cancel_event,
                progress_callback=persist,
                resume_progress=resume_progress,
            )
        except Exception as exc:
            error = redact(str(exc)) or "Transfer failed"
            self._repository.finish_job(
                job.id,
                JobState.FAILED,
                error=error,
                committed_rows=sum(
                    progress.rows_inserted
                    for progress in self._repository.list_table_progress(job.id)
                ),
                skipped_conflicts=sum(
                    progress.conflicts_skipped
                    for progress in self._repository.list_table_progress(job.id)
                ),
            )
            raise

        status = _job_status(result)
        for table in result.table_results:
            self._repository.upsert_table_progress(
                TableJobProgress(
                    job_id=job.id,
                    schema=table.schema,
                    name=table.name,
                    state=table.state,
                    last_committed_key=table.last_committed_key,
                    rows_read=table.rows_read,
                    rows_inserted=table.rows_inserted,
                    conflicts_skipped=table.conflicts_skipped,
                    batches_committed=table.batches_committed,
                    error=table.error,
                    updated_at=datetime.now(UTC),
                )
            )
        updated = self._repository.finish_job(
            job.id,
            status,
            error=result.error,
            committed_rows=result.committed_rows,
            skipped_conflicts=result.skipped_conflicts,
        )
        return updated, result


def _job_status(result: SyncResult) -> JobState:
    if result.cancelled:
        return JobState.CANCELLED
    if result.error is None and all(
        table.state is TableSyncState.COMPLETED for table in result.table_results
    ):
        return JobState.COMPLETED
    if any(table.rows_inserted > 0 for table in result.table_results):
        return JobState.PARTIALLY_FAILED
    return JobState.FAILED
