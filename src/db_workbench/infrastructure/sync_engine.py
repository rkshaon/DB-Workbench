"""Bounded insert-only PostgreSQL data transfer."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import MetaData, Select, Table, and_, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.sql import ColumnElement

from ..domain.data_sync import (
    SyncProgressEvent,
    SyncResult,
    SyncValidationError,
    TableSyncProgress,
    TableSyncState,
    TableTransferSpec,
)
from ..domain.profiles import ConnectionProfile, ProfileRole
from ..logging_setup import redact
from .postgres import build_connection_engine
from .sync_plan import build_sync_preflight

ProgressCallback = Callable[[SyncProgressEvent], None]


def run_transfer(
    source: ConnectionProfile,
    source_password: str | None,
    target: ConnectionProfile,
    target_password: str | None,
    selected_tables: tuple[tuple[str, str], ...],
    batch_size: int = 500,
    cancel_event: threading.Event | None = None,
    progress_callback: ProgressCallback | None = None,
    resume_progress: Mapping[tuple[str, str], TableSyncProgress] | None = None,
) -> SyncResult:
    """Copy missing rows from source to target in bounded batches."""

    if source.role is not ProfileRole.SOURCE:
        raise SyncValidationError("Sync requires a source profile.")
    if target.role is not ProfileRole.TARGET:
        raise SyncValidationError("Sync requires a target profile.")

    started_at = datetime.now(UTC)
    preflight = build_sync_preflight(
        source,
        source_password,
        target,
        target_password,
        selected_tables,
        batch_size,
    )
    if preflight.unsupported_tables:
        reasons = "; ".join(
            f"{table.object_path}: {table.reason}" for table in preflight.unsupported_tables
        )
        raise SyncValidationError(f"Unsupported tables selected: {reasons}")

    source_engine = build_connection_engine(source, source_password)
    target_engine = build_connection_engine(target, target_password, read_only=False)
    results: list[TableSyncProgress] = []
    completed_tables = 0
    error: str | None = None
    cancelled = False

    try:
        with source_engine.connect() as source_connection:
            for spec in preflight.ordered_tables:
                resume = (
                    resume_progress.get((spec.schema, spec.name))
                    if resume_progress is not None
                    else None
                )
                if resume is not None and resume.state is TableSyncState.COMPLETED:
                    results.append(resume)
                    completed_tables += 1
                    _emit(
                        progress_callback,
                        resume,
                        len(preflight.ordered_tables),
                        completed_tables,
                    )
                    continue

                progress = replace(
                    resume
                    or TableSyncProgress(
                        schema=spec.schema,
                        name=spec.name,
                        state=TableSyncState.RUNNING,
                    ),
                    state=TableSyncState.RUNNING,
                )
                _emit(progress_callback, progress, len(preflight.ordered_tables), completed_tables)
                try:
                    progress = _transfer_table(
                        spec=spec,
                        source_connection=source_connection,
                        target_engine=target_engine,
                        batch_size=batch_size,
                        cancel_event=cancel_event,
                        progress_callback=progress_callback,
                        total_tables=len(preflight.ordered_tables),
                        completed_tables=completed_tables,
                        resume=resume,
                    )
                except Exception as exc:
                    progress = replace(
                        progress,
                        state=TableSyncState.FAILED,
                        error=redact(str(exc)) or "Transfer failed",
                    )
                    results.append(progress)
                    error = progress.error
                    _emit(
                        progress_callback,
                        progress,
                        len(preflight.ordered_tables),
                        completed_tables,
                    )
                    break

                results.append(progress)
                completed_tables += 1
                _emit(
                    progress_callback,
                    progress,
                    len(preflight.ordered_tables),
                    completed_tables,
                )
                if progress.state is TableSyncState.CANCELLED:
                    cancelled = True
                    break
    finally:
        source_engine.dispose()
        target_engine.dispose()

    finished_at = datetime.now(UTC)
    return SyncResult(
        ok=error is None and not cancelled,
        cancelled=cancelled,
        started_at=started_at,
        finished_at=finished_at,
        table_results=tuple(results),
        error=error,
    )


def _transfer_table(
    *,
    spec: TableTransferSpec,
    source_connection: Connection,
    target_engine: Engine,
    batch_size: int,
    cancel_event: threading.Event | None,
    progress_callback: ProgressCallback | None,
    total_tables: int,
    completed_tables: int,
    resume: TableSyncProgress | None = None,
) -> TableSyncProgress:
    source_table = _reflect_table(source_connection, spec)
    last_key: tuple[object, ...] | None = resume.last_committed_key if resume is not None else None
    rows_read = resume.rows_read if resume is not None else 0
    rows_inserted = resume.rows_inserted if resume is not None else 0
    conflicts_skipped = resume.conflicts_skipped if resume is not None else 0
    batches_committed = resume.batches_committed if resume is not None else 0

    while True:
        if cancel_event is not None and cancel_event.is_set():
            return TableSyncProgress(
                schema=spec.schema,
                name=spec.name,
                state=TableSyncState.CANCELLED,
                rows_read=rows_read,
                rows_inserted=rows_inserted,
                conflicts_skipped=conflicts_skipped,
                batches_committed=batches_committed,
                last_committed_key=last_key,
            )

        statement = _batch_statement(source_table, spec, last_key, batch_size)
        rows = [dict(row) for row in source_connection.execute(statement).mappings().all()]
        if not rows:
            break

        rows_read += len(rows)
        with target_engine.begin() as target_connection:
            inserted = _insert_batch(target_connection, spec, rows)

        batches_committed += 1
        rows_inserted += inserted
        conflicts_skipped += len(rows) - inserted
        last_key = tuple(rows[-1][column] for column in spec.key_columns)

        _emit(
            progress_callback,
            TableSyncProgress(
                schema=spec.schema,
                name=spec.name,
                state=TableSyncState.RUNNING,
                rows_read=rows_read,
                rows_inserted=rows_inserted,
                conflicts_skipped=conflicts_skipped,
                batches_committed=batches_committed,
                last_committed_key=last_key,
            ),
            total_tables,
            completed_tables,
        )

        if len(rows) < batch_size:
            break

    return TableSyncProgress(
        schema=spec.schema,
        name=spec.name,
        state=TableSyncState.COMPLETED,
        rows_read=rows_read,
        rows_inserted=rows_inserted,
        conflicts_skipped=conflicts_skipped,
        batches_committed=batches_committed,
        last_committed_key=last_key,
    )


def _batch_statement(
    source_table: Table,
    spec: TableTransferSpec,
    last_key: tuple[object, ...] | None,
    batch_size: int,
) -> Select[Any]:
    table = source_table
    columns = [getattr(table.c, name) for name in spec.columns]
    statement = select(*columns).order_by(*[getattr(table.c, name) for name in spec.key_columns])
    if last_key is not None:
        statement = statement.where(_keyset_clause(table, spec.key_columns, last_key))
    return statement.limit(batch_size)


def _keyset_clause(
    table: Table,
    key_columns: tuple[str, ...],
    last_key: tuple[object, ...],
) -> ColumnElement[bool]:
    clauses: list[ColumnElement[bool]] = []
    for index, column_name in enumerate(key_columns):
        parts: list[ColumnElement[bool]] = []
        for previous_index in range(index):
            previous_column = getattr(table.c, key_columns[previous_index])
            parts.append(previous_column == last_key[previous_index])
        parts.append(getattr(table.c, column_name) > last_key[index])
        clauses.append(and_(*parts))
    return or_(*clauses)


def _insert_batch(
    target_connection: Connection,
    spec: TableTransferSpec,
    rows: list[dict[str, object]],
) -> int:
    target_table = _reflect_table(target_connection, spec)
    statement = pg_insert(target_table).values(rows).on_conflict_do_nothing().returning(literal(1))
    result = target_connection.execute(statement)
    return len(result.fetchall())


def _reflect_table(connection: Connection, spec: TableTransferSpec) -> Table:
    return Table(spec.name, MetaData(), schema=spec.schema, autoload_with=connection)


def _emit(
    callback: ProgressCallback | None,
    progress: TableSyncProgress,
    total_tables: int,
    completed_tables: int,
) -> None:
    if callback is None:
        return
    callback(
        SyncProgressEvent(
            table=progress,
            total_tables=total_tables,
            completed_tables=completed_tables,
        )
    )
