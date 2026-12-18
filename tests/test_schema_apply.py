from __future__ import annotations

from datetime import UTC, datetime

import pytest

from db_workbench.domain.metadata import (
    ColumnInfo,
    ConstraintInfo,
    DatabaseOverview,
    IndexInfo,
    MetadataSnapshot,
    SchemaInfo,
    TableInfo,
)
from db_workbench.domain.permissions import PermissionDiagnostics
from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.domain.schema_apply import (
    PlanPermissionError,
    StalePlanError,
    UnsupportedPlanError,
)
from db_workbench.domain.schema_comparison import compare_schemas, schema_spec_from_snapshot
from db_workbench.infrastructure.schema_apply import apply_schema_changes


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


def _snapshot(
    *,
    tables: tuple[TableInfo, ...] = (),
    schemas: tuple[str, ...] = ("public",),
) -> MetadataSnapshot:
    return MetadataSnapshot(
        overview=DatabaseOverview(
            current_user="reader",
            session_user="reader",
            current_database="app",
            server_version="PostgreSQL 18.0",
            server_address="127.0.0.1",
            server_port=5432,
            transaction_read_only=True,
            database_size_bytes=1024,
        ),
        permissions=PermissionDiagnostics(
            role="reader",
            is_superuser=False,
            can_create_databases=False,
            can_create_roles=False,
            is_replication=False,
            can_bypass_rls=False,
            can_connect=True,
            can_create_schema=False,
        ),
        schemas=tuple(SchemaInfo(name=name, size_bytes=0) for name in schemas),
        tables=tables,
        collected_at=datetime.now(UTC),
    )


def _table(name: str = "orders", columns: tuple[ColumnInfo, ...] = ()) -> TableInfo:
    return TableInfo(
        schema="public",
        name=name,
        kind="table",
        estimated_rows=0,
        exact_rows=None,
        table_size_bytes=0,
        index_size_bytes=0,
        total_size_bytes=0,
        columns=columns,
        constraints=(
            ConstraintInfo(
                name="orders_pkey",
                kind="primary key",
                definition="PRIMARY KEY (id)",
            ),
        ),
        indexes=(
            IndexInfo(
                name="orders_idx",
                is_unique=False,
                is_primary=False,
                method="btree",
                size_bytes=0,
                definition="CREATE INDEX orders_idx ON public.orders USING btree (id)",
            ),
        ),
        unsupported_notes=(),
    )


def _column(name: str = "id", *, nullable: bool = False, default: str | None = None) -> ColumnInfo:
    return ColumnInfo(
        name=name,
        ordinal_position=1,
        data_type="integer",
        udt_name="int4",
        formatted_type="integer",
        is_nullable=nullable,
        default=default,
        is_generated=False,
        generation_expression=None,
        is_identity=False,
        identity_generation=None,
    )


class FakeResult:
    def __init__(self, one_value: object = None, scalar_value: object = None) -> None:
        self._one_value = one_value
        self._scalar_value = scalar_value

    def one(self) -> object:
        return self._one_value

    def scalar_one(self) -> object:
        return self._scalar_value


class FakeConnection:
    def __init__(self, engine: FakeEngine) -> None:
        self._engine = engine

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, statement: object, params: object = None) -> FakeResult:
        query = str(statement)
        if "current_setting('transaction_read_only')" in query:
            return FakeResult(one_value=("app", "targetdb", self._engine.read_only_setting))
        if "has_database_privilege" in query:
            return FakeResult(scalar_value=self._engine.database_create)
        if "has_schema_privilege" in query:
            return FakeResult(scalar_value=self._engine.schema_create)
        if "pg_has_role" in query:
            return FakeResult(scalar_value=self._engine.owner_allowed)
        self._engine.executed.append(query)
        if self._engine.fail_on == query:
            raise RuntimeError("DDL failed")
        return FakeResult()


class FakeEngine:
    def __init__(self) -> None:
        self.executed: list[str] = []
        self.read_only_setting = "off"
        self.database_create = True
        self.schema_create = True
        self.owner_allowed = True
        self.fail_on: str | None = None

    def connect(self) -> FakeConnection:
        return FakeConnection(self)

    def begin(self) -> FakeConnection:
        return FakeConnection(self)

    def dispose(self) -> None:
        return None


def _fingerprint(source: MetadataSnapshot, target: MetadataSnapshot) -> str:
    return compare_schemas(
        schema_spec_from_snapshot(source),
        schema_spec_from_snapshot(target),
    ).fingerprint


def test_apply_schema_changes_rejects_stale_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    source = _snapshot(tables=(_table(),))
    target = _snapshot()
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.load_metadata",
        lambda profile, password: source if profile.id == "source" else target,
    )

    with pytest.raises(StalePlanError):
        apply_schema_changes(
            _profile(ProfileRole.SOURCE, "source"),
            None,
            _profile(ProfileRole.TARGET, "target"),
            None,
            "not-the-current-fingerprint",
        )


def test_apply_schema_changes_rejects_unsupported_differences(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _snapshot(tables=(_table(columns=(_column("id"),)),))
    target = _snapshot(
        tables=(
            _table(
                columns=(
                    ColumnInfo(
                        name="id",
                        ordinal_position=1,
                        data_type="bigint",
                        udt_name="int8",
                        formatted_type="bigint",
                        is_nullable=False,
                        default=None,
                        is_generated=False,
                        generation_expression=None,
                        is_identity=False,
                        identity_generation=None,
                    ),
                ),
            ),
        )
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.load_metadata",
        lambda profile, password: source if profile.id == "source" else target,
    )

    with pytest.raises(UnsupportedPlanError):
        apply_schema_changes(
            _profile(ProfileRole.SOURCE, "source"),
            None,
            _profile(ProfileRole.TARGET, "target"),
            None,
            _fingerprint(source, target),
        )


def test_apply_schema_changes_executes_generated_ddl(monkeypatch: pytest.MonkeyPatch) -> None:
    source = _snapshot(tables=(_table(columns=(_column("id"),)),))
    target = _snapshot()
    engine = FakeEngine()
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.load_metadata",
        lambda profile, password: source if profile.id == "source" else target,
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.build_connection_engine",
        lambda *args, **kwargs: engine,
    )

    result = apply_schema_changes(
        _profile(ProfileRole.SOURCE, "source"),
        None,
        _profile(ProfileRole.TARGET, "target"),
        None,
        _fingerprint(source, target),
    )

    assert result.ok is True
    assert result.partial is False
    assert any(
        statement.startswith('CREATE TABLE "public"."orders"') for statement in engine.executed
    )
    assert any(statement.startswith("CREATE INDEX orders_idx") for statement in engine.executed)


def test_apply_schema_changes_reports_partial_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    source = _snapshot(
        tables=(_table(columns=(_column("id"),)),),
        schemas=("public", "reporting"),
    )
    target = _snapshot(schemas=())
    engine = FakeEngine()
    engine.fail_on = (
        'CREATE TABLE "public"."orders" '
        '("id" integer NOT NULL, CONSTRAINT "orders_pkey" PRIMARY KEY (id))'
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.load_metadata",
        lambda profile, password: source if profile.id == "source" else target,
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.build_connection_engine",
        lambda *args, **kwargs: engine,
    )

    result = apply_schema_changes(
        _profile(ProfileRole.SOURCE, "source"),
        None,
        _profile(ProfileRole.TARGET, "target"),
        None,
        _fingerprint(source, target),
    )

    assert result.ok is False
    assert result.partial is True
    assert len(result.applied) == 2


def test_apply_schema_changes_requires_permissions(monkeypatch: pytest.MonkeyPatch) -> None:
    source = _snapshot(tables=(_table(columns=(_column("id"),)),))
    target = _snapshot()
    engine = FakeEngine()
    engine.schema_create = False
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.load_metadata",
        lambda profile, password: source if profile.id == "source" else target,
    )
    monkeypatch.setattr(
        "db_workbench.infrastructure.schema_apply.build_connection_engine",
        lambda *args, **kwargs: engine,
    )

    with pytest.raises(PlanPermissionError):
        apply_schema_changes(
            _profile(ProfileRole.SOURCE, "source"),
            None,
            _profile(ProfileRole.TARGET, "target"),
            None,
            _fingerprint(source, target),
        )

    assert engine.executed == []
