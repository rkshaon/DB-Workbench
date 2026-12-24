"""Read-only source-to-target schema comparison page."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.profiles import ConnectionProfile, ProfileRole
from ..domain.schema_apply import SchemaApplyResult
from ..domain.schema_comparison import SchemaComparison, SchemaDifference
from ..infrastructure.profile_service import ProfileService
from ..infrastructure.schema_apply import apply_schema_changes
from ..infrastructure.schema_compare import compare_profiles
from .accessibility import describe_widget
from .metadata_worker import MetadataTask


class SchemaComparisonPage(QWidget):
    """Compare source and target schemas and preview additive changes."""

    def __init__(self, profiles: ProfileService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._profiles = profiles
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self._comparison: SchemaComparison | None = None

        self._source_combo = QComboBox(self)
        self._target_combo = QComboBox(self)
        self._compare_button = QPushButton("Compare schemas", self)
        self._compare_button.clicked.connect(self.compare)
        self._apply_button = QPushButton("Apply approved plan", self)
        self._apply_button.clicked.connect(self.apply)
        self._apply_button.setEnabled(False)
        self._status_label = QLabel("Select source and target profiles.", self)
        self._fingerprint_label = QLabel("Plan fingerprint: —", self)

        self._differences = QTreeWidget(self)
        self._differences.setHeaderLabels(["Type", "Object", "Source", "Target", "Class"])
        self._differences.setSortingEnabled(True)

        self._plan = QPlainTextEdit(self)
        self._plan.setReadOnly(True)
        self._unsupported = QPlainTextEdit(self)
        self._unsupported.setReadOnly(True)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Source", self))
        controls.addWidget(self._source_combo, stretch=1)
        controls.addWidget(QLabel("Target", self))
        controls.addWidget(self._target_combo, stretch=1)
        controls.addWidget(self._compare_button)
        controls.addWidget(self._apply_button)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self._differences)

        right = QWidget(self)
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(QLabel("Plan preview", right))
        right_layout.addWidget(self._plan, stretch=1)
        right_layout.addWidget(QLabel("Unsupported differences", right))
        right_layout.addWidget(self._unsupported, stretch=1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self._status_label)
        layout.addWidget(self._fingerprint_label)
        layout.addWidget(splitter, stretch=1)

        self._apply_accessibility()
        self._load_profiles()

    def _apply_accessibility(self) -> None:
        describe_widget(self._source_combo, "Schema source", "Read-only source profile.")
        describe_widget(self._target_combo, "Schema target", "Target profile for approved changes.")
        describe_widget(
            self._differences, "Schema differences", "Classified source-to-target differences."
        )
        describe_widget(self._plan, "Plan preview", "Preview-only additive plan.")
        describe_widget(
            self._unsupported, "Unsupported differences", "Differences requiring manual review."
        )
        describe_widget(
            self._compare_button, "Compare schemas", "Compare source and target schemas."
        )
        describe_widget(
            self._apply_button, "Apply approved plan", "Apply only after explicit approval."
        )

    def compare(self) -> None:
        source = self._selected_profile(self._source_combo)
        target = self._selected_profile(self._target_combo)
        if source is None or target is None:
            self._status_label.setText("Select both source and target profiles.")
            return
        if source.role is not ProfileRole.SOURCE:
            self._status_label.setText("The source profile must have the source role.")
            return
        if target.role is not ProfileRole.TARGET:
            self._status_label.setText("The target profile must have the target role.")
            return

        self._status_label.setText(f"Comparing {source.display_name} → {target.display_name}...")
        self._compare_button.setEnabled(False)
        self._apply_button.setEnabled(False)
        task = MetadataTask(
            lambda: compare_profiles(
                source,
                self._profiles.get_saved_password(source.id),
                target,
                self._profiles.get_saved_password(target.id),
            )
        )
        task.signals.succeeded.connect(self._show_comparison)
        task.signals.failed.connect(self._show_error)
        task.signals.finished.connect(self._compare_finished)
        self._thread_pool.start(task)

    def apply(self) -> None:
        source = self._selected_profile(self._source_combo)
        target = self._selected_profile(self._target_combo)
        comparison = self._comparison
        if source is None or target is None or comparison is None:
            self._status_label.setText("Compare a source and target before applying.")
            return
        if not comparison.operations:
            self._status_label.setText("There are no approved operations to apply.")
            return
        if comparison.unsupported_differences:
            self._status_label.setText(
                "Unsupported differences remain; resolve them before applying."
            )
            return

        actions = "\n".join(
            f"{index + 1}. {operation.description}"
            for index, operation in enumerate(comparison.operations)
        )
        answer = QMessageBox.question(
            self,
            "Apply approved schema plan",
            "Apply the approved schema plan to the target below?\n\n"
            f"Target: {target.display_name} [{target.role.value}]\n"
            f"Database: {target.username}@{target.host}:{target.port}/{target.database}\n\n"
            "Planned actions:\n"
            f"{actions}\n\n"
            "This executes DDL against the target. The source remains read-only.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._status_label.setText("Applying approved schema plan...")
        self._compare_button.setEnabled(False)
        self._apply_button.setEnabled(False)
        task = MetadataTask(
            lambda: apply_schema_changes(
                source,
                self._profiles.get_saved_password(source.id),
                target,
                self._profiles.get_saved_password(target.id),
                comparison.fingerprint,
            )
        )
        task.signals.succeeded.connect(self._show_apply_result)
        task.signals.failed.connect(self._show_error)
        task.signals.finished.connect(self._compare_finished)
        self._thread_pool.start(task)

    def shutdown(self) -> None:
        self._thread_pool.clear()
        self._thread_pool.waitForDone(15_000)

    def _load_profiles(self) -> None:
        self._source_combo.blockSignals(True)
        self._target_combo.blockSignals(True)
        self._source_combo.clear()
        self._target_combo.clear()

        for profile in self._profiles.list_profiles():
            label = f"{profile.display_name} [{profile.role.value}]"
            self._source_combo.addItem(label, profile.id)
            self._target_combo.addItem(label, profile.id)

        self._source_combo.blockSignals(False)
        self._target_combo.blockSignals(False)
        self._compare_button.setEnabled(self._source_combo.count() > 0)

    def _selected_profile(self, combo: QComboBox) -> ConnectionProfile | None:
        profile_id = combo.currentData()
        if profile_id is None:
            return None
        try:
            return self._profiles.get_profile(str(profile_id))
        except LookupError:
            return None

    def _show_comparison(self, result: object) -> None:
        if not isinstance(result, SchemaComparison):
            self._show_error("Unexpected comparison result")
            return

        self._comparison = result
        self._status_label.setText(
            f"Compared {result.source_label} → {result.target_label} "
            f"at {result.generated_at:%Y-%m-%d %H:%M:%S %Z}"
        )
        self._fingerprint_label.setText(f"Plan fingerprint: {result.fingerprint}")
        self._populate_differences(result.differences)
        self._plan.setPlainText(self._format_plan(result))
        self._unsupported.setPlainText(self._format_differences(result.unsupported_differences))
        self._apply_button.setEnabled(
            bool(result.operations) and not result.unsupported_differences
        )

    def _populate_differences(self, differences: tuple[SchemaDifference, ...]) -> None:
        self._differences.clear()
        for difference in differences:
            item = QTreeWidgetItem(
                [
                    difference.kind.value,
                    difference.object_path,
                    difference.source_value or "—",
                    difference.target_value or "—",
                    difference.classification.value,
                ]
            )
            item.setToolTip(1, difference.note)
            self._differences.addTopLevelItem(item)

    @staticmethod
    def _format_plan(comparison: SchemaComparison) -> str:
        if not comparison.operations:
            return "No supported additive operations are planned."

        return "\n".join(
            f"{index + 1}. [{operation.kind.value}] {operation.description}"
            for index, operation in enumerate(comparison.operations)
        )

    @staticmethod
    def _format_differences(differences: tuple[SchemaDifference, ...]) -> str:
        if not differences:
            return "No unsupported differences."

        return "\n".join(
            f"- [{difference.kind.value}] {difference.object_path}: {difference.note}"
            for difference in differences
        )

    def _show_error(self, error: str) -> None:
        self._status_label.setText(error)
        self._plan.clear()
        self._unsupported.setPlainText(error)

    def _show_apply_result(self, result: object) -> None:
        if not isinstance(result, SchemaApplyResult):
            self._show_error("Unexpected schema application result")
            return

        if result.ok:
            self._status_label.setText(
                f"Applied {len(result.applied)} schema operation(s) to the target."
            )
            self._apply_button.setEnabled(False)
            return

        message = result.error or "Schema application failed"
        if result.partial:
            message = f"Partial application: {len(result.applied)} operation(s) applied. {message}"
        self._show_error(message)

    def _compare_finished(self) -> None:
        self._compare_button.setEnabled(self._source_combo.count() > 0)
        self._apply_button.setEnabled(
            self._comparison is not None
            and bool(self._comparison.operations)
            and not self._comparison.unsupported_differences
        )
