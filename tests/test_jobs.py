from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from db_workbench.domain.data_sync import TableSyncState
from db_workbench.domain.jobs import (
    JobState,
    TableJobProgress,
    TransferJob,
    deserialize_key,
    serialize_key,
)
from db_workbench.infrastructure.job_repository import JobRepository
from db_workbench.infrastructure.local_db import create_local_engine, run_migrations


def _job(job_id: str = "job-1") -> TransferJob:
    now = datetime.now(UTC)
    return TransferJob(
        id=job_id,
        source_profile_id="source",
        target_profile_id="target",
        source_label="Primary source [source]",
        target_label="Primary target [target]",
        selected_tables=(("public", "orders"),),
        batch_size=500,
        status=JobState.QUEUED,
        created_at=now,
        started_at=None,
        finished_at=None,
        error=None,
        committed_rows=0,
        skipped_conflicts=0,
    )


def _progress(job_id: str = "job-1") -> TableJobProgress:
    return TableJobProgress(
        job_id=job_id,
        schema="public",
        name="orders",
        state=TableSyncState.RUNNING,
        last_committed_key=(1, "abc"),
        rows_read=2,
        rows_inserted=1,
        conflicts_skipped=1,
        batches_committed=1,
        error=None,
        updated_at=datetime.now(UTC),
    )


def test_key_serialization_round_trip() -> None:
    key = (
        1,
        "text",
        True,
        Decimal("12.50"),
        datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        UUID("12345678-1234-5678-1234-567812345678"),
        b"bytes",
    )

    restored = deserialize_key(serialize_key(key))

    assert restored == key


def test_job_repository_persists_progress_and_interruption(tmp_path: Path) -> None:
    database_path = tmp_path / "db.sqlite3"
    run_migrations(database_path)
    engine = create_local_engine(database_path)
    repository = JobRepository(engine)

    created = repository.create_job(_job())
    assert created.status is JobState.QUEUED

    running = repository.mark_running(created.id)
    assert running.status is JobState.RUNNING

    repository.upsert_table_progress(_progress(created.id))
    progress = repository.list_table_progress(created.id)

    assert progress[0].last_committed_key == (1, "abc")
    assert progress[0].batches_committed == 1

    interrupted = repository.mark_interrupted_running()
    assert interrupted == 1
    assert repository.get_job(created.id).status is JobState.INTERRUPTED
    assert repository.list_table_progress(created.id)[0].state is TableSyncState.INTERRUPTED

    engine.dispose()
