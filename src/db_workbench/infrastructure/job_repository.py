"""SQLite persistence for transfer jobs and per-table progress."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    insert,
    select,
    update,
)
from sqlalchemy.engine import RowMapping

from ..domain.data_sync import TableSyncState
from ..domain.jobs import (
    JobNotFoundError,
    JobState,
    TableJobProgress,
    TransferJob,
    deserialize_key,
    serialize_key,
)

metadata = MetaData()

transfer_jobs = Table(
    "transfer_jobs",
    metadata,
    Column("id", String(length=36), nullable=False),
    Column("source_profile_id", String(length=36), nullable=False),
    Column("target_profile_id", String(length=36), nullable=False),
    Column("source_label", String(length=255), nullable=False),
    Column("target_label", String(length=255), nullable=False),
    Column("selected_tables", Text, nullable=False),
    Column("batch_size", Integer, nullable=False),
    Column("status", String(length=32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=True),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("error", Text, nullable=True),
    Column("committed_rows", Integer, nullable=False),
    Column("skipped_conflicts", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("id", name="pk_transfer_jobs"),
)

table_job_progress = Table(
    "table_job_progress",
    metadata,
    Column("job_id", String(length=36), nullable=False),
    Column("schema", String(length=255), nullable=False),
    Column("table", String(length=255), nullable=False),
    Column("state", String(length=32), nullable=False),
    Column("last_committed_key", Text, nullable=True),
    Column("rows_read", Integer, nullable=False),
    Column("rows_inserted", Integer, nullable=False),
    Column("conflicts_skipped", Integer, nullable=False),
    Column("batches_committed", Integer, nullable=False),
    Column("error", Text, nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["job_id"],
        ["transfer_jobs.id"],
        name="fk_table_job_progress_job_id",
        ondelete="CASCADE",
    ),
    PrimaryKeyConstraint("job_id", "schema", "table", name="pk_table_job_progress"),
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("Expected datetime value")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class JobRepository:
    """Local metadata repository for persistent transfer jobs."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create_job(self, job: TransferJob) -> TransferJob:
        with self._engine.begin() as connection:
            connection.execute(
                insert(transfer_jobs).values(
                    id=job.id,
                    source_profile_id=job.source_profile_id,
                    target_profile_id=job.target_profile_id,
                    source_label=job.source_label,
                    target_label=job.target_label,
                    selected_tables=json.dumps(job.selected_tables),
                    batch_size=job.batch_size,
                    status=job.status.value,
                    created_at=job.created_at,
                    started_at=job.started_at,
                    finished_at=job.finished_at,
                    error=job.error,
                    committed_rows=job.committed_rows,
                    skipped_conflicts=job.skipped_conflicts,
                    updated_at=_utc_now(),
                )
            )
        return self.get_job(job.id)

    def get_job(self, job_id: str) -> TransferJob:
        with self._engine.connect() as connection:
            row = (
                connection.execute(select(transfer_jobs).where(transfer_jobs.c.id == job_id))
                .mappings()
                .first()
            )
        if row is None:
            raise JobNotFoundError(job_id)
        return self._to_job(row)

    def list_jobs(self, limit: int = 100) -> list[TransferJob]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(transfer_jobs).order_by(transfer_jobs.c.created_at.desc()).limit(limit)
                )
                .mappings()
                .all()
            )
        return [self._to_job(row) for row in rows]

    def mark_running(self, job_id: str, started_at: datetime | None = None) -> TransferJob:
        self.get_job(job_id)
        with self._engine.begin() as connection:
            connection.execute(
                update(transfer_jobs)
                .where(transfer_jobs.c.id == job_id)
                .values(
                    status=JobState.RUNNING.value, started_at=started_at or _utc_now(), error=None
                )
            )
        return self.get_job(job_id)

    def finish_job(
        self,
        job_id: str,
        status: JobState,
        *,
        error: str | None = None,
        committed_rows: int = 0,
        skipped_conflicts: int = 0,
        finished_at: datetime | None = None,
    ) -> TransferJob:
        self.get_job(job_id)
        with self._engine.begin() as connection:
            connection.execute(
                update(transfer_jobs)
                .where(transfer_jobs.c.id == job_id)
                .values(
                    status=status.value,
                    error=error,
                    committed_rows=committed_rows,
                    skipped_conflicts=skipped_conflicts,
                    finished_at=finished_at or _utc_now(),
                    updated_at=_utc_now(),
                )
            )
        return self.get_job(job_id)

    def reset_for_resume(self, job_id: str) -> TransferJob:
        self.get_job(job_id)
        with self._engine.begin() as connection:
            connection.execute(
                update(transfer_jobs)
                .where(transfer_jobs.c.id == job_id)
                .values(
                    status=JobState.RUNNING.value,
                    started_at=_utc_now(),
                    finished_at=None,
                    error=None,
                )
            )
        return self.get_job(job_id)

    def upsert_table_progress(self, progress: TableJobProgress) -> None:
        values = {
            "job_id": progress.job_id,
            "schema": progress.schema,
            "table": progress.name,
            "state": progress.state.value,
            "last_committed_key": serialize_key(progress.last_committed_key),
            "rows_read": progress.rows_read,
            "rows_inserted": progress.rows_inserted,
            "conflicts_skipped": progress.conflicts_skipped,
            "batches_committed": progress.batches_committed,
            "error": progress.error,
            "updated_at": progress.updated_at,
        }
        with self._engine.begin() as connection:
            existing = connection.execute(
                select(table_job_progress.c.job_id).where(
                    (table_job_progress.c.job_id == progress.job_id)
                    & (table_job_progress.c.schema == progress.schema)
                    & (table_job_progress.c.table == progress.name)
                )
            ).scalar_one_or_none()
            if existing is None:
                connection.execute(insert(table_job_progress).values(values))
            else:
                connection.execute(
                    update(table_job_progress)
                    .where(
                        (table_job_progress.c.job_id == progress.job_id)
                        & (table_job_progress.c.schema == progress.schema)
                        & (table_job_progress.c.table == progress.name)
                    )
                    .values(values)
                )

    def list_table_progress(self, job_id: str) -> list[TableJobProgress]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(table_job_progress)
                    .where(table_job_progress.c.job_id == job_id)
                    .order_by(table_job_progress.c.schema, table_job_progress.c.table)
                )
                .mappings()
                .all()
            )
        return [self._to_progress(row) for row in rows]

    def mark_interrupted_running(self) -> int:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(transfer_jobs)
                .where(transfer_jobs.c.status == JobState.RUNNING.value)
                .values(status=JobState.INTERRUPTED.value, updated_at=_utc_now())
            )
            connection.execute(
                update(table_job_progress)
                .where(
                    table_job_progress.c.state.in_(
                        {TableSyncState.RUNNING.value, TableSyncState.QUEUED.value}
                    )
                )
                .values(state=TableSyncState.INTERRUPTED.value, updated_at=_utc_now())
            )
        return result.rowcount

    @staticmethod
    def _to_job(row: RowMapping) -> TransferJob:
        return TransferJob(
            id=str(row["id"]),
            source_profile_id=str(row["source_profile_id"]),
            target_profile_id=str(row["target_profile_id"]),
            source_label=str(row["source_label"]),
            target_label=str(row["target_label"]),
            selected_tables=tuple(
                (str(item[0]), str(item[1])) for item in json.loads(str(row["selected_tables"]))
            ),
            batch_size=int(row["batch_size"]),
            status=JobState(str(row["status"])),
            created_at=_as_utc(row["created_at"]),
            started_at=_as_utc(row["started_at"]) if row["started_at"] is not None else None,
            finished_at=_as_utc(row["finished_at"]) if row["finished_at"] is not None else None,
            error=str(row["error"]) if row["error"] is not None else None,
            committed_rows=int(row["committed_rows"]),
            skipped_conflicts=int(row["skipped_conflicts"]),
        )

    @staticmethod
    def _to_progress(row: RowMapping) -> TableJobProgress:
        return TableJobProgress(
            job_id=str(row["job_id"]),
            schema=str(row["schema"]),
            name=str(row["table"]),
            state=TableSyncState(str(row["state"])),
            last_committed_key=deserialize_key(
                str(row["last_committed_key"]) if row["last_committed_key"] is not None else None
            ),
            rows_read=int(row["rows_read"]),
            rows_inserted=int(row["rows_inserted"]),
            conflicts_skipped=int(row["conflicts_skipped"]),
            batches_committed=int(row["batches_committed"]),
            error=str(row["error"]) if row["error"] is not None else None,
            updated_at=_as_utc(row["updated_at"]),
        )
