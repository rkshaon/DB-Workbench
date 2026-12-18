from __future__ import annotations

from datetime import UTC, datetime

import pytest

from db_workbench.domain.metadata import UnsupportedFeatureError
from db_workbench.domain.profiles import ConnectionProfile, ProfileRole
from db_workbench.infrastructure.metadata import (
    CatalogRows,
    build_snapshot,
    exact_row_count,
    load_metadata,
)


def _profile() -> ConnectionProfile:
    return ConnectionProfile(
        id="profile-1",
        display_name="Primary source",
        host="db.example",
        port=5432,
        database="app",
        username="reader",
        role=ProfileRole.SOURCE,
        sslmode="require",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        secret_reference="ref-1",
    )


def _rows() -> CatalogRows:
    return CatalogRows(
        overview={
            "current_user": "reader",
            "session_user": "reader",
            "current_database": "app",
            "server_version": "PostgreSQL 18.0",
            "server_address": "127.0.0.1",
            "server_port": 5432,
            "transaction_read_only": "on",
            "database_size_bytes": 1024,
        },
        permissions={
            "role": "reader",
            "is_superuser": False,
            "can_create_databases": False,
            "can_create_roles": False,
            "is_replication": False,
            "can_bypass_rls": False,
            "can_connect": True,
            "can_create_schema": False,
        },
        schemas=[{"name": "public", "size_bytes": 2048}],
        relations=[
            {
                "schema": "public",
                "table": "orders",
                "kind": "r",
                "estimated_rows": 10,
                "table_size_bytes": 100,
                "index_size_bytes": 20,
                "total_size_bytes": 120,
            },
            {
                "schema": "public",
                "table": "orders_view",
                "kind": "v",
                "estimated_rows": -1,
                "table_size_bytes": 0,
                "index_size_bytes": 0,
                "total_size_bytes": 0,
            },
        ],
        columns=[
            {
                "schema": "public",
                "table": "orders",
                "name": "id",
                "ordinal_position": 1,
                "data_type": "integer",
                "udt_name": "int4",
                "formatted_type": "integer",
                "is_nullable": "NO",
                "default": None,
                "is_generated": "NEVER",
                "generation_expression": None,
                "is_identity": "YES",
                "identity_generation": "ALWAYS",
            }
        ],
        constraints=[
            {
                "schema": "public",
                "table": "orders",
                "name": "orders_pkey",
                "kind": "p",
                "definition": "PRIMARY KEY (id)",
            }
        ],
        indexes=[
            {
                "schema": "public",
                "table": "orders",
                "name": "orders_pkey",
                "is_unique": True,
                "is_primary": True,
                "method": "btree",
                "size_bytes": 16,
                "definition": "CREATE UNIQUE INDEX orders_pkey ON public.orders USING btree (id)",
            }
        ],
    )


def test_build_snapshot_groups_metadata_and_labels_estimates() -> None:
    snapshot = build_snapshot(_rows())

    assert snapshot.overview.current_user == "reader"
    assert snapshot.overview.database_size_bytes == 1024
    assert snapshot.schemas[0].name == "public"

    orders = next(table for table in snapshot.tables if table.name == "orders")
    assert orders.kind == "table"
    assert orders.estimated_rows == 10
    assert orders.exact_rows is None
    assert orders.columns[0].name == "id"
    assert orders.columns[0].is_identity is True
    assert orders.constraints[0].kind == "primary key"
    assert orders.indexes[0].is_primary is True

    view = next(table for table in snapshot.tables if table.name == "orders_view")
    assert view.kind == "view"
    assert view.estimated_rows is None


def test_build_snapshot_reports_unsupported_features() -> None:
    rows = _rows()
    rows.relations.append(
        {
            "schema": "public",
            "table": "remote",
            "kind": "f",
            "estimated_rows": 5,
            "table_size_bytes": 0,
            "index_size_bytes": 0,
            "total_size_bytes": 0,
        }
    )
    rows.columns.append(
        {
            "schema": "public",
            "table": "remote",
            "name": "payload",
            "ordinal_position": 1,
            "data_type": "USER-DEFINED",
            "udt_name": "custom_type",
            "formatted_type": "public.custom_type",
            "is_nullable": "YES",
            "default": None,
            "is_generated": "NEVER",
            "generation_expression": None,
            "is_identity": "NO",
            "identity_generation": None,
        }
    )

    snapshot = build_snapshot(rows)
    remote = next(table for table in snapshot.tables if table.name == "remote")

    assert remote.kind == "foreign table"
    assert any("Foreign table" in note for note in remote.unsupported_notes)
    assert any("User-defined" in note for note in remote.unsupported_notes)


def test_exact_row_count_rejects_unsupported_relation_kinds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResult:
        def scalar_one_or_none(self) -> str:
            return "v"

    class FakeConnection:
        def __enter__(self) -> FakeConnection:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, *args: object, **kwargs: object) -> FakeResult:
            return FakeResult()

    class FakeEngine:
        def connect(self) -> FakeConnection:
            return FakeConnection()

        def dispose(self) -> None:
            return None

    monkeypatch.setattr(
        "db_workbench.infrastructure.metadata.build_connection_engine",
        lambda *args, **kwargs: FakeEngine(),
    )

    with pytest.raises(UnsupportedFeatureError):
        exact_row_count(_profile(), "hunter2", "public", "orders_view")


def test_load_metadata_redacts_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_engine(*args: object, **kwargs: object) -> object:
        raise RuntimeError("login failed password=hunter2")

    monkeypatch.setattr(
        "db_workbench.infrastructure.metadata.build_connection_engine",
        failing_engine,
    )

    with pytest.raises(RuntimeError) as error:
        load_metadata(_profile(), "hunter2")

    assert "hunter2" not in str(error.value)
    assert "password=<redacted>" in str(error.value)
