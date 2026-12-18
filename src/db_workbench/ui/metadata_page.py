"""Read-only PostgreSQL metadata explorer page."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.metadata import MetadataSnapshot, TableInfo
from ..domain.profiles import ConnectionProfile
from ..infrastructure.metadata import exact_row_count, load_metadata
from ..infrastructure.profile_service import ProfileService
from .metadata_worker import MetadataTask


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "—"
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TiB"


class MetadataPage(QWidget):
    """Display read-only metadata for a selected connection profile."""

    def __init__(self, profiles: ProfileService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._profiles = profiles
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self._snapshot: MetadataSnapshot | None = None
        self._tables_by_key: dict[tuple[str, str], TableInfo] = {}
        self._exact_counts: dict[tuple[str, str], tuple[int, str]] = {}

        self._profile_combo = QComboBox(self)
        self._profile_combo.currentIndexChanged.connect(self.refresh)
        self._refresh_button = QPushButton("Refresh", self)
        self._refresh_button.clicked.connect(self.refresh)
        self._count_button = QPushButton("Exact row count", self)
        self._count_button.clicked.connect(self._request_exact_count)
        self._count_button.setEnabled(False)
        self._status_label = QLabel("Select a connection profile to inspect metadata.", self)
        self._collection_label = QLabel("Collected: never", self)

        self._tree = QTreeWidget(self)
        self._tree.setHeaderLabels(["Object", "Kind", "Rows / size"])
        self._tree.itemSelectionChanged.connect(self._on_selection_changed)

        self._overview = QPlainTextEdit(self)
        self._overview.setReadOnly(True)

        self._columns = self._make_table(
            ("Name", "Type", "Nullable", "Default", "Generated", "Identity")
        )
        self._constraints = self._make_table(("Name", "Kind", "Definition"))
        self._indexes = self._make_table(
            ("Name", "Unique", "Primary", "Method", "Size", "Definition")
        )

        tabs = QTabWidget(self)
        tabs.addTab(self._overview, "Overview")
        tabs.addTab(self._columns, "Columns")
        tabs.addTab(self._constraints, "Constraints")
        tabs.addTab(self._indexes, "Indexes")

        left = QWidget(self)
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self._tree, stretch=1)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(left)
        splitter.addWidget(tabs)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Connection profile", self))
        controls.addWidget(self._profile_combo, stretch=1)
        controls.addWidget(self._refresh_button)
        controls.addWidget(self._count_button)

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self._status_label)
        layout.addWidget(self._collection_label)
        layout.addWidget(splitter, stretch=1)

        self._load_profiles()

    def refresh(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            self._status_label.setText("Select a connection profile to inspect metadata.")
            return

        self._status_label.setText(f"Loading metadata for {profile.display_name}...")
        self._collection_label.setText("Collected: never")
        self._exact_counts.clear()
        self._refresh_button.setEnabled(False)
        self._count_button.setEnabled(False)

        task = MetadataTask(
            lambda: load_metadata(profile, self._profiles.get_saved_password(profile.id))
        )
        task.signals.succeeded.connect(self._show_snapshot)
        task.signals.failed.connect(self._show_error)
        task.signals.finished.connect(self._load_finished)
        self._thread_pool.start(task)

    def shutdown(self) -> None:
        self._thread_pool.clear()
        self._thread_pool.waitForDone(15_000)

    def _load_profiles(self) -> None:
        self._profile_combo.blockSignals(True)
        self._profile_combo.clear()
        for profile in self._profiles.list_profiles():
            self._profile_combo.addItem(
                f"{profile.display_name} [{profile.role.value}]",
                profile.id,
            )
        self._profile_combo.blockSignals(False)
        self._refresh_button.setEnabled(self._profile_combo.count() > 0)

    def _selected_profile(self) -> ConnectionProfile | None:
        profile_id = self._profile_combo.currentData()
        if profile_id is None:
            return None
        try:
            return self._profiles.get_profile(str(profile_id))
        except LookupError:
            return None

    def _selected_table(self) -> TableInfo | None:
        items = self._tree.selectedItems()
        if not items:
            return None
        key = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(key, tuple) or len(key) != 2:
            return None
        return self._tables_by_key.get((str(key[0]), str(key[1])))

    def _show_snapshot(self, snapshot: object) -> None:
        if not isinstance(snapshot, MetadataSnapshot):
            self._show_error("Unexpected metadata result")
            return

        self._snapshot = snapshot
        self._tables_by_key = {(table.schema, table.name): table for table in snapshot.tables}
        self._populate_tree(snapshot)
        self._collection_label.setText(f"Collected: {snapshot.collected_at:%Y-%m-%d %H:%M:%S %Z}")
        self._status_label.setText("Metadata loaded.")

    def _populate_tree(self, snapshot: MetadataSnapshot) -> None:
        self._tree.clear()
        schema_sizes = {schema.name: schema.size_bytes for schema in snapshot.schemas}
        schema_items: dict[str, QTreeWidgetItem] = {}

        for table in snapshot.tables:
            schema_item = schema_items.get(table.schema)
            if schema_item is None:
                schema_item = QTreeWidgetItem(
                    [table.schema, "schema", _format_bytes(schema_sizes.get(table.schema))]
                )
                self._tree.addTopLevelItem(schema_item)
                schema_items[table.schema] = schema_item

            rows = table.estimated_rows
            rows_text = f"~{rows:,} rows" if rows is not None else "rows: —"
            table_item = QTreeWidgetItem(
                [table.name, table.kind, f"{rows_text}, {_format_bytes(table.total_size_bytes)}"]
            )
            table_item.setData(0, Qt.ItemDataRole.UserRole, (table.schema, table.name))
            schema_item.addChild(table_item)

        self._tree.expandAll()
        if self._tree.topLevelItemCount() > 0:
            first_schema = self._tree.topLevelItem(0)
            if first_schema is not None and first_schema.childCount() > 0:
                first_table = first_schema.child(0)
                if first_table is not None:
                    self._tree.setCurrentItem(first_table)

    def _on_selection_changed(self) -> None:
        table = self._selected_table()
        self._count_button.setEnabled(
            table is not None and table.kind in {"table", "partitioned table"}
        )
        if table is not None:
            self._show_table(table)

    def _show_table(self, table: TableInfo) -> None:
        exact = self._exact_counts.get((table.schema, table.name))
        overview_lines = self._overview_header_lines()
        overview_lines.extend(
            (
                "",
                f"Table: {table.schema}.{table.name}",
                f"Kind: {table.kind}",
                f"Estimated rows: {table.estimated_rows:,}"
                if table.estimated_rows is not None
                else "Estimated rows: —",
                f"Exact rows: {exact[0]:,} (counted {exact[1]})"
                if exact is not None
                else "Exact rows: not counted",
                f"Table size: {_format_bytes(table.table_size_bytes)}",
                f"Index size: {_format_bytes(table.index_size_bytes)}",
                f"Total size: {_format_bytes(table.total_size_bytes)}",
            )
        )
        if table.unsupported_notes:
            overview_lines.extend(("", "Notes:", *table.unsupported_notes))
        self._overview.setPlainText("\n".join(overview_lines))

        self._fill_table(
            self._columns,
            [
                (
                    column.name,
                    column.data_type,
                    "yes" if column.is_nullable else "no",
                    column.default or "—",
                    "yes" if column.is_generated else "no",
                    f"{column.identity_generation}" if column.is_identity else "no",
                )
                for column in table.columns
            ],
        )
        self._fill_table(
            self._constraints,
            [(item.name, item.kind, item.definition) for item in table.constraints],
        )
        self._fill_table(
            self._indexes,
            [
                (
                    item.name,
                    "yes" if item.is_unique else "no",
                    "yes" if item.is_primary else "no",
                    item.method,
                    _format_bytes(item.size_bytes),
                    item.definition,
                )
                for item in table.indexes
            ],
        )

    def _show_error(self, error: str) -> None:
        self._status_label.setText(error)
        self._overview.setPlainText(error)

    def _overview_header_lines(self) -> list[str]:
        if self._snapshot is None:
            return []

        overview = self._snapshot.overview
        permissions = self._snapshot.permissions
        address = overview.server_address or "local socket"
        if overview.server_port is not None:
            address = f"{address}:{overview.server_port}"

        lines = [
            f"Database: {overview.current_database}",
            f"Current user: {overview.current_user}",
            f"Session user: {overview.session_user}",
            f"Server: {overview.server_version}",
            f"Address: {address}",
            f"Database size: {_format_bytes(overview.database_size_bytes)}",
            f"Read-only transaction: {'yes' if overview.transaction_read_only else 'no'}",
            "",
            "Permission diagnostics:",
            f"Role: {permissions.role}",
            f"CONNECT: {'yes' if permissions.can_connect else 'no'}",
            f"CREATE schema: {'yes' if permissions.can_create_schema else 'no'}",
        ]
        if permissions.warnings:
            lines.extend(("Warnings:", *permissions.warnings))
        return lines

    def _load_finished(self) -> None:
        self._refresh_button.setEnabled(self._profile_combo.count() > 0)
        self._on_selection_changed()

    def _request_exact_count(self) -> None:
        profile = self._selected_profile()
        table = self._selected_table()
        if profile is None or table is None:
            return

        answer = QMessageBox.question(
            self,
            "Exact row count",
            f"Run COUNT(*) on {table.schema}.{table.name}?\n\n"
            "This can be expensive on large tables and may take time.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._status_label.setText(f"Counting rows in {table.schema}.{table.name}...")
        self._count_button.setEnabled(False)
        task = MetadataTask(
            lambda: exact_row_count(
                profile,
                self._profiles.get_saved_password(profile.id),
                table.schema,
                table.name,
            )
        )
        task.signals.succeeded.connect(lambda result: self._show_exact_count(table, result))
        task.signals.failed.connect(self._show_error)
        task.signals.finished.connect(self._load_finished)
        self._thread_pool.start(task)

    def _show_exact_count(self, table: TableInfo, result: object) -> None:
        if not isinstance(result, int):
            self._show_error("Unexpected exact row count result")
            return

        self._exact_counts[(table.schema, table.name)] = (
            result,
            f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S %Z}",
        )
        self._show_table(replace(table, exact_rows=result))

    @staticmethod
    def _make_table(headers: tuple[str, ...]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        return table

    @staticmethod
    def _fill_table(table: QTableWidget, rows: list[tuple[object, ...]]) -> None:
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                table.setItem(row_index, column_index, QTableWidgetItem(str(value)))
