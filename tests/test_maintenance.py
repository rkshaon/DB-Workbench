from __future__ import annotations

from datetime import UTC, datetime

import pytest

from db_workbench.domain.maintenance import (
    MaintenanceOperation,
    MaintenancePermissionError,
    MaintenanceValidationError,
)
from db_workbench.domain.metadata import (
    DatabaseOverview,
    MetadataSnapshot,
    SchemaInfo,
    TableInfo,
)
from db_workbench.domain.permissions import PermissionDiagnostics
from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.infrastructure.local_db import create_local_engine, run_migrations
from db_workbench.infrastructure.maintenance_repository import MaintenanceRepository
from db_workbench.infrastructure.maintenance_service import (
    MaintenanceService,
    operation_sql,
)


class FakeProfiles:
    def get_saved_password(self, profile_id: str) -> str | None:
        return None


def _profile(role: ProfileRole = ProfileRole.TARGET) -> ConnectionProfile:
    return ConnectionProfile(
        id="target",
        display_name="Primary target",
        host="db.example",
        port=5432,
        database="app",
        username="writer",
        role=role,
        sslmode="require",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        secret_reference=None,
    )


def _snapshot() -> MetadataSnapshot:
    return MetadataSnapshot(
        overview=DatabaseOverview(
            current_user="writer",
            session_user="writer",
            current_database="app",
            server_version="PostgreSQL 18.0",
            server_address="127.0.0.1",
            server_port=5432,
            transaction_read_only=False,
            database_size_bytes=1024,
        ),
        permissions=PermissionDiagnostics(
            role="writer",
            is_superuser=False,
            can_create_databases=True,
            can_create_roles=False,
            is_replication=False,
            can_bypass_rls=False,
            can_connect=True,
            can_create_schema=True,
        ),
        schemas=(SchemaInfo(name="public", size_bytes=1024),),
        tables=(
            TableInfo(
                schema="public",
                name="orders",
                kind="table",
                estimated_rows=10,
                exact_rows=None,
                table_size_bytes=100,
                index_size_bytes=10,
                total_size_bytes=110,
                columns=(),
                constraints=(),
                indexes=(),
                unsupported_notes=(),
            ),
        ),
        collected_at=datetime.now(UTC),
    )


def _service(tmp_path) -> MaintenanceService:
    database_path = tmp_path / "db.sqlite3"
    run_migrations(database_path)
    engine = create_local_engine(database_path)
    return MaintenanceService(FakeProfiles(), MaintenanceRepository(engine))


def test_operation_sql_is_whitelisted_and_quoted() -> None:
    assert operation_sql(MaintenanceOperation.ANALYZE, "public", "orders") == (
        'ANALYZE "public"."orders"'
    )
    assert operation_sql(MaintenanceOperation.VACUUM, "public", "orders") == (
        'VACUUM "public"."orders"'
    )


def test_maintenance_requires_target_profile(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = _service(tmp_path)
    monkeypatch.setattr(
        "db_workbench.infrastructure.maintenance_service.load_metadata",
        lambda *args, **kwargs: _snapshot(),
    )

    with pytest.raises(MaintenanceValidationError):
        service.preview(
            _profile(ProfileRole.SOURCE), MaintenanceOperation.ANALYZE, (("public", "orders"),)
        )


class FakeResult:
    def scalar_one(self) -> object:
        return "off"


class FakeConnection:
    def __init__(self, allow: bool = True) -> None:
        self.allow = allow
        self.executed: list[str] = []

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execution_options(self, **kwargs: object) -> FakeConnection:
        return self

    def execute(self, statement: object, params: object = None) -> FakeResult:
        query = str(statement)
        if "pg_has_role" in query or "current_setting('transaction_read_only')" in query:
            return FakeResult()
        self.executed.append(query)
        return FakeResult()


class FakeEngine:
    def __init__(self, connection: FakeConnection) -> None:
        self.connection = connection

    def connect(self) -> FakeConnection:
        return self.connection

    def dispose(self) -> None:
        return None


def test_execute_runs_only_approved_sql_and_records_audit(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    connection = FakeConnection()
    monkeypatch.setattr(
        "db_workbench.infrastructure.maintenance_service.load_metadata",
        lambda *args, **kwargs: _snapshot(),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.maintenance_service.build_connection_engine",
        lambda *args, **kwargs: FakeEngine(connection),
    )

    result = service.execute(
        _profile(),
        MaintenanceOperation.VACUUM,
        (("public", "orders"),),
    )

    assert result.ok is True
    assert connection.executed == ['VACUUM "public"."orders"']
    audits = service._repository.list_audits()
    assert audits[0].status == "completed"
    assert audits[0].completed_count == 1


def test_permission_failure_aborts_before_sql(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)

    class NoPermissionConnection(FakeConnection):
        def execute(self, statement: object, params: object = None) -> FakeResult:
            query = str(statement)
            if "pg_has_role" in query:

                class Result:
                    def scalar_one(self) -> object:
                        return False

                return Result()
            if "current_setting('transaction_read_only')" in query:
                return FakeResult()
            self.executed.append(query)
            return FakeResult()

    connection = NoPermissionConnection()
    monkeypatch.setattr(
        "db_workbench.infrastructure.maintenance_service.load_metadata",
        lambda *args, **kwargs: _snapshot(),
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.maintenance_service.build_connection_engine",
        lambda *args, **kwargs: FakeEngine(connection),
    )

    with pytest.raises(MaintenancePermissionError):
        service.execute(_profile(), MaintenanceOperation.ANALYZE, (("public", "orders"),))

    assert connection.executed == []
