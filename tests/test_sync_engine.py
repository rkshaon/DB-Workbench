from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table, literal
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db_workbench.domain.data_sync import (
    SyncPreflight,
    SyncProgressEvent,
    TableSyncProgress,
    TableSyncState,
    TableTransferSpec,
)
from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.infrastructure.sync_engine import run_transfer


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


def _spec() -> TableTransferSpec:
    return TableTransferSpec(
        schema="public",
        name="orders",
        columns=("id", "label"),
        key_columns=("id",),
        dependencies=(),
        warnings=(),
    )


def test_insert_statement_is_conflict_do_nothing_only() -> None:
    table = Table(
        "orders",
        MetaData(),
        Column("id", Integer, primary_key=True),
        Column("label", String),
    )
    statement = (
        pg_insert(table)
        .values([{"id": 1, "label": "a"}])
        .on_conflict_do_nothing()
        .returning(literal(1))
    )
    sql = str(statement.compile(dialect=postgresql.dialect()))

    assert "ON CONFLICT DO NOTHING" in sql
    assert "DO UPDATE" not in sql.upper()
    assert "UPDATE " not in sql.upper()
    assert "DELETE " not in sql.upper()


class FakeResult:
    def __init__(self, batches: list[list[dict[str, object]]]) -> None:
        self._batches = batches

    def mappings(self) -> FakeResult:
        return self

    def all(self) -> list[dict[str, object]]:
        return self._batches.pop(0) if self._batches else []


class FakeSourceConnection:
    def __init__(self, batches: list[list[dict[str, object]]]) -> None:
        self.batches = batches

    def __enter__(self) -> FakeSourceConnection:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, statement: object) -> FakeResult:
        return FakeResult(self.batches)


class FakeTargetConnection:
    def __init__(self, engine: FakeEngine) -> None:
        self._engine = engine

    def __enter__(self) -> FakeTargetConnection:
        return self

    def __exit__(self, *args: object) -> None:
        self._engine.commits += 1
        return None


class FakeEngine:
    def __init__(self, batches: list[list[dict[str, object]]]) -> None:
        self.batches = batches
        self.commits = 0

    def connect(self) -> FakeSourceConnection:
        return FakeSourceConnection(self.batches)

    def begin(self) -> FakeTargetConnection:
        return FakeTargetConnection(self)

    def dispose(self) -> None:
        return None


def test_run_transfer_batches_commits_and_reports_conflicts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batches = [
        [{"id": 1, "label": "a"}, {"id": 2, "label": "b"}],
        [{"id": 3, "label": "c"}],
    ]
    source_engine = FakeEngine(batches)
    target_engine = FakeEngine([])
    events: list[SyncProgressEvent] = []

    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine.build_sync_preflight",
        lambda *args, **kwargs: SyncPreflight(
            ordered_tables=(_spec(),),
            unsupported_tables=(),
            warnings=(),
        ),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine.build_connection_engine",
        lambda profile, password, read_only=True, **kwargs: (
            source_engine if read_only else target_engine
        ),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._reflect_table",
        lambda connection, spec: object(),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._batch_statement",
        lambda table, spec, last_key, batch_size: object(),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._insert_batch",
        lambda connection, spec, rows: len(rows) - 1,
    )

    result = run_transfer(
        _profile(ProfileRole.SOURCE, "source"),
        None,
        _profile(ProfileRole.TARGET, "target"),
        None,
        (("public", "orders"),),
        batch_size=2,
        progress_callback=events.append,
    )

    assert result.ok is True
    assert result.table_results[0].rows_read == 3
    assert result.table_results[0].rows_inserted == 1
    assert result.table_results[0].conflicts_skipped == 2
    assert result.table_results[0].batches_committed == 2
    assert target_engine.commits == 2
    assert events[-1].table.state is TableSyncState.COMPLETED


def test_run_transfer_resumes_after_persisted_cursor(monkeypatch: pytest.MonkeyPatch) -> None:
    source_engine = FakeEngine([[{"id": 7, "label": "g"}]])
    target_engine = FakeEngine([])
    seen_last_keys: list[tuple[object, ...] | None] = []

    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine.build_sync_preflight",
        lambda *args, **kwargs: SyncPreflight(
            ordered_tables=(_spec(),),
            unsupported_tables=(),
            warnings=(),
        ),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine.build_connection_engine",
        lambda profile, password, read_only=True, **kwargs: (
            source_engine if read_only else target_engine
        ),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._reflect_table",
        lambda connection, spec: object(),
    )

    def batch_statement(
        table: object, spec: TableTransferSpec, last_key, batch_size: int
    ) -> object:
        seen_last_keys.append(last_key)
        return object()

    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._batch_statement",
        batch_statement,
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._insert_batch",
        lambda connection, spec, rows: len(rows),
    )

    result = run_transfer(
        _profile(ProfileRole.SOURCE, "source"),
        None,
        _profile(ProfileRole.TARGET, "target"),
        None,
        (("public", "orders"),),
        batch_size=10,
        resume_progress={
            ("public", "orders"): TableSyncProgress(
                schema="public",
                name="orders",
                state=TableSyncState.RUNNING,
                rows_read=5,
                rows_inserted=4,
                conflicts_skipped=1,
                batches_committed=1,
                last_committed_key=(5,),
            )
        },
    )

    assert result.ok is True
    assert seen_last_keys == [(5,)]
    assert result.table_results[0].rows_read == 6
    assert result.table_results[0].rows_inserted == 5
    assert result.table_results[0].conflicts_skipped == 1
    batches = [
        [{"id": 1, "label": "a"}],
        [{"id": 2, "label": "b"}],
    ]
    source_engine = FakeEngine(batches)
    target_engine = FakeEngine([])
    cancel_event = threading.Event()

    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine.build_sync_preflight",
        lambda *args, **kwargs: SyncPreflight(
            ordered_tables=(_spec(),),
            unsupported_tables=(),
            warnings=(),
        ),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine.build_connection_engine",
        lambda profile, password, read_only=True, **kwargs: (
            source_engine if read_only else target_engine
        ),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._reflect_table",
        lambda connection, spec: object(),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._batch_statement",
        lambda table, spec, last_key, batch_size: object(),
    )

    def insert_batch(
        connection: object, spec: TableTransferSpec, rows: list[dict[str, object]]
    ) -> int:
        cancel_event.set()
        return len(rows)

    monkeypatch.setattr(
        "db_workbench.infrastructure.sync_engine._insert_batch",
        insert_batch,
    )

    result = run_transfer(
        _profile(ProfileRole.SOURCE, "source"),
        None,
        _profile(ProfileRole.TARGET, "target"),
        None,
        (("public", "orders"),),
        batch_size=1,
        cancel_event=cancel_event,
    )

    assert result.ok is False
    assert result.cancelled is True
    assert result.table_results[0].rows_inserted == 1
    assert result.table_results[0].state is TableSyncState.CANCELLED
