from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pytestqt.qtbot import QtBot

from db_workbench.app import bootstrap
from db_workbench.domain.metadata import (
    ColumnInfo,
    DatabaseOverview,
    IndexInfo,
    MetadataSnapshot,
    SchemaInfo,
    TableInfo,
)
from db_workbench.domain.permissions import PermissionDiagnostics
from db_workbench.domain.profiles import ProfileInput, ProfileRole
from db_workbench.logging_setup import shutdown_logging
from db_workbench.ui.metadata_page import MetadataPage


def _snapshot() -> MetadataSnapshot:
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
        schemas=(SchemaInfo(name="public", size_bytes=2048),),
        tables=(
            TableInfo(
                schema="public",
                name="orders",
                kind="table",
                estimated_rows=10,
                exact_rows=None,
                table_size_bytes=100,
                index_size_bytes=20,
                total_size_bytes=120,
                columns=(
                    ColumnInfo(
                        name="id",
                        ordinal_position=1,
                        data_type="integer",
                        udt_name="int4",
                        formatted_type="integer",
                        is_nullable=False,
                        default=None,
                        is_generated=False,
                        generation_expression=None,
                        is_identity=True,
                        identity_generation="ALWAYS",
                    ),
                ),
                constraints=(),
                indexes=(
                    IndexInfo(
                        name="orders_pkey",
                        is_unique=True,
                        is_primary=True,
                        method="btree",
                        size_bytes=16,
                        definition=(
                            "CREATE UNIQUE INDEX orders_pkey ON public.orders USING btree (id)"
                        ),
                    ),
                ),
                unsupported_notes=(),
            ),
        ),
        collected_at=datetime.now(UTC),
    )


def test_metadata_page_loads_snapshot_and_populates_views(
    qtbot: QtBot,
    temp_home: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    try:
        context = bootstrap()
    finally:
        shutdown_logging()

    context.profiles.create_profile(
        ProfileInput(
            display_name="Primary source",
            host="db.example",
            port=5432,
            database="app",
            username="reader",
            role=ProfileRole.SOURCE,
            sslmode="require",
            password=None,
        )
    )

    monkeypatch.setattr(
        "db_workbench.ui.metadata_page.load_metadata",
        lambda *args, **kwargs: _snapshot(),
    )
    page = MetadataPage(context.profiles)
    qtbot.addWidget(page)

    assert page._profile_combo.count() == 1
    page.refresh()
    qtbot.waitUntil(lambda: page._snapshot is not None, timeout=2000)

    assert page._tree.topLevelItemCount() == 1
    assert page._tree.topLevelItem(0).text(0) == "public"
    assert page._tree.topLevelItem(0).child(0).text(0) == "orders"
    assert "Estimated rows: 10" in page._overview.toPlainText()

    context.engine.dispose()
