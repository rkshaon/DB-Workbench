from datetime import UTC, datetime
from pathlib import Path

from pytestqt.qtbot import QtBot

from db_workbench.app import bootstrap
from db_workbench.domain.profiles import ProfileInput, ProfileRole
from db_workbench.domain.schema_comparison import (
    DifferenceClassification,
    DifferenceKind,
    PlanOperation,
    PlanOperationKind,
    SchemaComparison,
    SchemaDifference,
)
from db_workbench.logging_setup import shutdown_logging
from db_workbench.ui.schema_comparison_page import SchemaComparisonPage


def _comparison() -> SchemaComparison:
    return SchemaComparison(
        source_label="Primary source [source]",
        target_label="Primary target [target]",
        differences=(
            SchemaDifference(
                kind=DifferenceKind.MISSING_TABLE,
                classification=DifferenceClassification.PLAN_SAFE,
                object_path="public.orders",
                source_value="table",
                target_value="missing",
                note="Create missing table.",
            ),
            SchemaDifference(
                kind=DifferenceKind.COLUMN_TYPE_MISMATCH,
                classification=DifferenceClassification.UNSUPPORTED,
                object_path="public.orders.id",
                source_value="integer/int4",
                target_value="bigint/int8",
                note="Existing column types differ.",
            ),
        ),
        operations=(
            PlanOperation(
                kind=PlanOperationKind.CREATE_TABLE,
                object_path="public.orders",
                description="CREATE TABLE public.orders with 1 columns",
            ),
        ),
        fingerprint="abc123",
        generated_at=datetime.now(UTC),
    )


def test_schema_comparison_page_displays_plan_and_differences(
    qtbot: QtBot,
    temp_home: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    try:
        context = bootstrap()
    finally:
        shutdown_logging()

    for name, role in (
        ("Primary source", ProfileRole.SOURCE),
        ("Primary target", ProfileRole.TARGET),
    ):
        context.profiles.create_profile(
            ProfileInput(
                display_name=name,
                host="db.example",
                port=5432,
                database="app",
                username="reader",
                role=role,
                sslmode="require",
                password=None,
            )
        )

    monkeypatch.setattr(
        "db_workbench.ui.schema_comparison_page.compare_profiles",
        lambda *args, **kwargs: _comparison(),
    )
    page = SchemaComparisonPage(context.profiles)
    qtbot.addWidget(page)

    assert page._source_combo.count() == 2
    assert page._target_combo.count() == 2

    page._source_combo.setCurrentIndex(0)
    page._target_combo.setCurrentIndex(1)
    page.compare()
    qtbot.waitUntil(lambda: page._comparison is not None, timeout=2000)

    assert page._fingerprint_label.text() == "Plan fingerprint: abc123"
    assert "CREATE TABLE public.orders" in page._plan.toPlainText()
    assert "Existing column types differ." in page._unsupported.toPlainText()

    context.engine.dispose()
