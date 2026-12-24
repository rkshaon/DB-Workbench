from datetime import UTC, datetime

import pytest

from db_workbench.domain.data_sync import (
    SyncResult,
    TableSyncProgress,
    TableSyncState,
)
from db_workbench.domain.jobs import JobState, JobStateError
from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.infrastructure.job_repository import JobRepository
from db_workbench.infrastructure.job_service import JobService
from db_workbench.infrastructure.local_db import create_local_engine, run_migrations


class FakeProfiles:
    def __init__(self) -> None:
        self.source = _profile(ProfileRole.SOURCE, "source")
        self.target = _profile(ProfileRole.TARGET, "target")

    def get_profile(self, profile_id: str) -> ConnectionProfile:
        return self.source if profile_id == "source" else self.target

    def get_saved_password(self, profile_id: str) -> str | None:
        return None


class FakeRunner:
    def __init__(self) -> None:
        self.resume_progress = None

    def __call__(self, *args: object, **kwargs: object) -> SyncResult:
        self.resume_progress = kwargs.get("resume_progress")
        progress = TableSyncProgress(
            schema="public",
            name="orders",
            state=TableSyncState.COMPLETED,
            rows_read=2,
            rows_inserted=1,
            conflicts_skipped=1,
            batches_committed=1,
            last_committed_key=(1,),
        )
        return SyncResult(
            ok=True,
            cancelled=False,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            table_results=(progress,),
        )


def _profile(role: ProfileRole, profile_id: str) -> ConnectionProfile:
    return ConnectionProfile(
        id=profile_id,
        display_name="Profile",
        host="db.example",
        port=5432,
        database="app",
        username="reader",
        role=role,
        sslmode="require",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        secret_reference=None,
    )


def _service(tmp_path) -> tuple[JobService, JobRepository, FakeRunner]:
    database_path = tmp_path / "db.sqlite3"
    run_migrations(database_path)
    engine = create_local_engine(database_path)
    repository = JobRepository(engine)
    runner = FakeRunner()
    return JobService(repository, FakeProfiles(), runner), repository, runner


def test_start_job_persists_progress_and_result(tmp_path) -> None:
    service, repository, _ = _service(tmp_path)

    job, result = service.start_job(
        FakeProfiles().source,
        FakeProfiles().target,
        (("public", "orders"),),
        500,
    )

    assert result.ok is True
    assert repository.get_job(job.id).status is JobState.COMPLETED
    assert repository.get_job(job.id).committed_rows == 1
    assert repository.list_table_progress(job.id)[0].state is TableSyncState.COMPLETED


def test_resume_job_uses_persisted_cursor(tmp_path) -> None:
    service, repository, runner = _service(tmp_path)
    job, _ = service.start_job(
        FakeProfiles().source,
        FakeProfiles().target,
        (("public", "orders"),),
        500,
    )
    repository.finish_job(job.id, JobState.INTERRUPTED, committed_rows=1, skipped_conflicts=1)

    service.resume_job(job.id)

    assert runner.resume_progress is not None
    assert runner.resume_progress[("public", "orders")].last_committed_key == (1,)


def test_resume_rejects_completed_jobs(tmp_path) -> None:
    service, repository, _ = _service(tmp_path)
    job, _ = service.start_job(
        FakeProfiles().source,
        FakeProfiles().target,
        (("public", "orders"),),
        500,
    )

    with pytest.raises(JobStateError):
        service.resume_job(job.id)

    assert repository.get_job(job.id).status is JobState.COMPLETED
