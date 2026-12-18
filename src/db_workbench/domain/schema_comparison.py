"""Read-only schema comparison models and planning rules."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .metadata import MetadataSnapshot

_SUPPORTED_INDEX_METHODS = frozenset({"btree", "hash", "gin", "gist", "brin"})
_VOLATILE_DEFAULT_TOKENS = (
    "now(",
    "current_",
    "nextval(",
    "random(",
    "gen_random_uuid(",
    "clock_timestamp(",
)


class DifferenceKind(StrEnum):
    MISSING_SCHEMA = "missing_schema"
    EXTRA_SCHEMA = "extra_schema"
    MISSING_TABLE = "missing_table"
    EXTRA_TABLE = "extra_table"
    TABLE_KIND_MISMATCH = "table_kind_mismatch"
    MISSING_COLUMN = "missing_column"
    EXTRA_COLUMN = "extra_column"
    COLUMN_TYPE_MISMATCH = "column_type_mismatch"
    COLUMN_NULLABILITY_MISMATCH = "column_nullability_mismatch"
    COLUMN_DEFAULT_MISMATCH = "column_default_mismatch"
    COLUMN_IDENTITY_MISMATCH = "column_identity_mismatch"
    COLUMN_GENERATED_MISMATCH = "column_generated_mismatch"
    MISSING_CONSTRAINT = "missing_constraint"
    EXTRA_CONSTRAINT = "extra_constraint"
    CONSTRAINT_MISMATCH = "constraint_mismatch"
    MISSING_INDEX = "missing_index"
    EXTRA_INDEX = "extra_index"
    INDEX_MISMATCH = "index_mismatch"
    UNSUPPORTED_FEATURE = "unsupported_feature"


class DifferenceClassification(StrEnum):
    PLAN_SAFE = "plan_safe"
    UNSUPPORTED = "unsupported"
    TARGET_ONLY = "target_only"


class PlanOperationKind(StrEnum):
    CREATE_SCHEMA = "create_schema"
    CREATE_TABLE = "create_table"
    ADD_COLUMN = "add_column"
    CREATE_INDEX = "create_index"


@dataclass(frozen=True, slots=True)
class ColumnSpec:
    name: str
    ordinal_position: int
    data_type: str
    udt_name: str | None
    formatted_type: str
    is_nullable: bool
    default: str | None
    is_generated: bool
    generation_expression: str | None
    is_identity: bool
    identity_generation: str | None


@dataclass(frozen=True, slots=True)
class ConstraintSpec:
    name: str
    kind: str
    definition: str


@dataclass(frozen=True, slots=True)
class IndexSpec:
    name: str
    is_unique: bool
    is_primary: bool
    method: str
    definition: str


@dataclass(frozen=True, slots=True)
class TableSpec:
    schema: str
    name: str
    kind: str
    columns: tuple[ColumnSpec, ...]
    constraints: tuple[ConstraintSpec, ...]
    indexes: tuple[IndexSpec, ...]
    unsupported_notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SchemaSpec:
    schemas: tuple[str, ...]
    tables: tuple[TableSpec, ...]


@dataclass(frozen=True, slots=True)
class SchemaDifference:
    kind: DifferenceKind
    classification: DifferenceClassification
    object_path: str
    source_value: str | None
    target_value: str | None
    note: str


@dataclass(frozen=True, slots=True)
class PlanOperation:
    kind: PlanOperationKind
    object_path: str
    description: str


@dataclass(frozen=True, slots=True)
class SchemaComparison:
    source_label: str
    target_label: str
    differences: tuple[SchemaDifference, ...]
    operations: tuple[PlanOperation, ...]
    fingerprint: str
    generated_at: datetime

    @property
    def unsupported_differences(self) -> tuple[SchemaDifference, ...]:
        return tuple(
            difference
            for difference in self.differences
            if difference.classification is DifferenceClassification.UNSUPPORTED
        )

    @property
    def target_only_differences(self) -> tuple[SchemaDifference, ...]:
        return tuple(
            difference
            for difference in self.differences
            if difference.classification is DifferenceClassification.TARGET_ONLY
        )


def schema_spec_from_snapshot(snapshot: MetadataSnapshot) -> SchemaSpec:
    """Normalize metadata into comparison-only schema specifications."""

    return SchemaSpec(
        schemas=tuple(schema.name for schema in snapshot.schemas),
        tables=tuple(
            TableSpec(
                schema=table.schema,
                name=table.name,
                kind=table.kind,
                columns=tuple(
                    ColumnSpec(
                        name=column.name,
                        ordinal_position=column.ordinal_position,
                        data_type=column.data_type,
                        udt_name=column.udt_name,
                        formatted_type=column.formatted_type,
                        is_nullable=column.is_nullable,
                        default=column.default,
                        is_generated=column.is_generated,
                        generation_expression=column.generation_expression,
                        is_identity=column.is_identity,
                        identity_generation=column.identity_generation,
                    )
                    for column in table.columns
                ),
                constraints=tuple(
                    ConstraintSpec(
                        name=constraint.name,
                        kind=constraint.kind,
                        definition=constraint.definition,
                    )
                    for constraint in table.constraints
                ),
                indexes=tuple(
                    IndexSpec(
                        name=index.name,
                        is_unique=index.is_unique,
                        is_primary=index.is_primary,
                        method=index.method,
                        definition=index.definition,
                    )
                    for index in table.indexes
                ),
                unsupported_notes=table.unsupported_notes,
            )
            for table in snapshot.tables
        ),
    )


def compare_schemas(
    source: SchemaSpec,
    target: SchemaSpec,
    source_label: str = "source",
    target_label: str = "target",
) -> SchemaComparison:
    """Classify schema differences and build an additive-only plan preview."""

    differences: list[SchemaDifference] = []
    operations: list[PlanOperation] = []

    source_schemas = set(source.schemas)
    target_schemas = set(target.schemas)

    for schema_name in sorted(source_schemas - target_schemas):
        object_path = schema_name
        differences.append(
            SchemaDifference(
                kind=DifferenceKind.MISSING_SCHEMA,
                classification=DifferenceClassification.PLAN_SAFE,
                object_path=object_path,
                source_value="present",
                target_value="missing",
                note="Create missing schema.",
            )
        )
        operations.append(
            PlanOperation(
                kind=PlanOperationKind.CREATE_SCHEMA,
                object_path=object_path,
                description=f"CREATE SCHEMA {schema_name}",
            )
        )

    for schema_name in sorted(target_schemas - source_schemas):
        differences.append(
            SchemaDifference(
                kind=DifferenceKind.EXTRA_SCHEMA,
                classification=DifferenceClassification.TARGET_ONLY,
                object_path=schema_name,
                source_value="missing",
                target_value="present",
                note="Target-only schema; no action planned.",
            )
        )

    source_tables = {(table.schema, table.name): table for table in source.tables}
    target_tables = {(table.schema, table.name): table for table in target.tables}

    for key in sorted(source_tables.keys() | target_tables.keys()):
        source_table = source_tables.get(key)
        target_table = target_tables.get(key)
        object_path = f"{key[0]}.{key[1]}"

        if source_table is not None and target_table is None:
            safe, note = _missing_table_policy(source_table)
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.MISSING_TABLE,
                    classification=(
                        DifferenceClassification.PLAN_SAFE
                        if safe
                        else DifferenceClassification.UNSUPPORTED
                    ),
                    object_path=object_path,
                    source_value=source_table.kind,
                    target_value="missing",
                    note=note,
                )
            )
            if safe:
                operations.append(
                    PlanOperation(
                        kind=PlanOperationKind.CREATE_TABLE,
                        object_path=object_path,
                        description=(
                            f"CREATE TABLE {object_path} with {len(source_table.columns)} columns"
                        ),
                    )
                )
            continue

        if source_table is None and target_table is not None:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.EXTRA_TABLE,
                    classification=DifferenceClassification.TARGET_ONLY,
                    object_path=object_path,
                    source_value="missing",
                    target_value=target_table.kind,
                    note="Target-only table; no action planned.",
                )
            )
            continue

        if source_table is None or target_table is None:
            continue

        if source_table.kind != target_table.kind:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.TABLE_KIND_MISMATCH,
                    classification=DifferenceClassification.UNSUPPORTED,
                    object_path=object_path,
                    source_value=source_table.kind,
                    target_value=target_table.kind,
                    note="Existing relation kind differs; manual review required.",
                )
            )

        _compare_table_children(source_table, target_table, differences, operations)

    for note in sorted(
        {note for table in source.tables for note in table.unsupported_notes}
        | {note for table in target.tables for note in table.unsupported_notes}
    ):
        differences.append(
            SchemaDifference(
                kind=DifferenceKind.UNSUPPORTED_FEATURE,
                classification=DifferenceClassification.UNSUPPORTED,
                object_path="schema",
                source_value=None,
                target_value=None,
                note=note,
            )
        )

    fingerprint = _fingerprint(source, target, operations)
    return SchemaComparison(
        source_label=source_label,
        target_label=target_label,
        differences=tuple(differences),
        operations=tuple(operations),
        fingerprint=fingerprint,
        generated_at=datetime.now().astimezone(),
    )


def _compare_table_children(
    source_table: TableSpec,
    target_table: TableSpec,
    differences: list[SchemaDifference],
    operations: list[PlanOperation],
) -> None:
    object_path = f"{source_table.schema}.{source_table.name}"

    source_columns = {column.name: column for column in source_table.columns}
    target_columns = {column.name: column for column in target_table.columns}
    for column_name in sorted(source_columns.keys() | target_columns.keys()):
        source_column = source_columns.get(column_name)
        target_column = target_columns.get(column_name)
        column_path = f"{object_path}.{column_name}"

        if source_column is not None and target_column is None:
            safe, note = _missing_column_policy(source_column)
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.MISSING_COLUMN,
                    classification=(
                        DifferenceClassification.PLAN_SAFE
                        if safe
                        else DifferenceClassification.UNSUPPORTED
                    ),
                    object_path=column_path,
                    source_value=_column_value(source_column),
                    target_value="missing",
                    note=note,
                )
            )
            if safe:
                operations.append(
                    PlanOperation(
                        kind=PlanOperationKind.ADD_COLUMN,
                        object_path=column_path,
                        description=f"ADD COLUMN {column_path}",
                    )
                )
            continue

        if source_column is None and target_column is not None:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.EXTRA_COLUMN,
                    classification=DifferenceClassification.TARGET_ONLY,
                    object_path=column_path,
                    source_value="missing",
                    target_value=_column_value(target_column),
                    note="Target-only column; no action planned.",
                )
            )
            continue

        if source_column is None or target_column is None:
            continue

        for kind, source_value, target_value, note in _column_mismatches(
            source_column, target_column
        ):
            differences.append(
                SchemaDifference(
                    kind=kind,
                    classification=DifferenceClassification.UNSUPPORTED,
                    object_path=column_path,
                    source_value=source_value,
                    target_value=target_value,
                    note=note,
                )
            )

    source_constraints = {
        (constraint.name, constraint.kind): constraint for constraint in source_table.constraints
    }
    target_constraints = {
        (constraint.name, constraint.kind): constraint for constraint in target_table.constraints
    }
    for key in sorted(source_constraints.keys() | target_constraints.keys()):
        source_constraint = source_constraints.get(key)
        target_constraint = target_constraints.get(key)
        constraint_path = f"{object_path}.{key[0]}"

        if source_constraint is not None and target_constraint is None:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.MISSING_CONSTRAINT,
                    classification=DifferenceClassification.UNSUPPORTED,
                    object_path=constraint_path,
                    source_value=_constraint_value(source_constraint),
                    target_value="missing",
                    note="Constraint creation requires manual review.",
                )
            )
        elif source_constraint is None and target_constraint is not None:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.EXTRA_CONSTRAINT,
                    classification=DifferenceClassification.TARGET_ONLY,
                    object_path=constraint_path,
                    source_value="missing",
                    target_value=_constraint_value(target_constraint),
                    note="Target-only constraint; no action planned.",
                )
            )
        elif (
            source_constraint is not None
            and target_constraint is not None
            and source_constraint != target_constraint
        ):
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.CONSTRAINT_MISMATCH,
                    classification=DifferenceClassification.UNSUPPORTED,
                    object_path=constraint_path,
                    source_value=_constraint_value(source_constraint),
                    target_value=_constraint_value(target_constraint),
                    note="Existing constraint differs; manual review required.",
                )
            )

    source_indexes = {index.name: index for index in source_table.indexes}
    target_indexes = {index.name: index for index in target_table.indexes}
    for index_name in sorted(source_indexes.keys() | target_indexes.keys()):
        source_index = source_indexes.get(index_name)
        target_index = target_indexes.get(index_name)
        index_path = f"{object_path}.{index_name}"

        if source_index is not None and target_index is None:
            safe, note = _missing_index_policy(source_index)
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.MISSING_INDEX,
                    classification=(
                        DifferenceClassification.PLAN_SAFE
                        if safe
                        else DifferenceClassification.UNSUPPORTED
                    ),
                    object_path=index_path,
                    source_value=_index_value(source_index),
                    target_value="missing",
                    note=note,
                )
            )
            if safe:
                operations.append(
                    PlanOperation(
                        kind=PlanOperationKind.CREATE_INDEX,
                        object_path=index_path,
                        description=f"CREATE INDEX {index_path}",
                    )
                )
        elif source_index is None and target_index is not None:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.EXTRA_INDEX,
                    classification=DifferenceClassification.TARGET_ONLY,
                    object_path=index_path,
                    source_value="missing",
                    target_value=_index_value(target_index),
                    note="Target-only index; no action planned.",
                )
            )
        elif source_index is not None and target_index is not None and source_index != target_index:
            differences.append(
                SchemaDifference(
                    kind=DifferenceKind.INDEX_MISMATCH,
                    classification=DifferenceClassification.UNSUPPORTED,
                    object_path=index_path,
                    source_value=_index_value(source_index),
                    target_value=_index_value(target_index),
                    note="Existing index differs; manual review required.",
                )
            )


def _missing_table_policy(table: TableSpec) -> tuple[bool, str]:
    if table.kind != "table":
        return False, "Only ordinary tables can be planned for creation."

    if table.unsupported_notes:
        return False, "Table has unsupported metadata notes."

    for column in table.columns:
        if column.is_generated or column.is_identity:
            return False, "Generated and identity columns require manual review."
        if column.data_type == "USER-DEFINED":
            return False, "User-defined column types require manual review."
        if column.default is not None and _is_volatile_default(column.default):
            return False, "Volatile defaults require manual review."

    for constraint in table.constraints:
        if constraint.kind not in {"primary key", "unique"}:
            return False, "Unsupported constraints require manual review."

    for index in table.indexes:
        if index.is_primary:
            continue
        if index.is_unique:
            return False, "Unique indexes require manual review."
        if index.method not in _SUPPORTED_INDEX_METHODS:
            return False, f"Unsupported index method: {index.method}"

    return True, "Create missing table with reviewed columns."


def _missing_column_policy(column: ColumnSpec) -> tuple[bool, str]:
    if column.is_generated or column.is_identity:
        return False, "Generated and identity columns are not planned automatically."

    if column.default is not None and _is_volatile_default(column.default):
        return False, "Volatile defaults are not planned automatically."

    if column.is_nullable or column.default is not None:
        return True, "Add missing column as an additive change."

    return False, "Missing NOT NULL columns require manual review."


def _missing_index_policy(index: IndexSpec) -> tuple[bool, str]:
    if index.is_unique or index.is_primary:
        return False, "Unique and primary indexes require manual review."

    if index.method not in _SUPPORTED_INDEX_METHODS:
        return False, f"Unsupported index method: {index.method}"

    return True, "Create missing non-unique index."


def _is_volatile_default(default: str) -> bool:
    normalized = default.lower()
    return any(token in normalized for token in _VOLATILE_DEFAULT_TOKENS)


def _column_mismatches(
    source: ColumnSpec,
    target: ColumnSpec,
) -> list[tuple[DifferenceKind, str, str, str]]:
    mismatches: list[tuple[DifferenceKind, str, str, str]] = []

    if (
        source.data_type,
        source.udt_name,
        source.formatted_type,
    ) != (target.data_type, target.udt_name, target.formatted_type):
        mismatches.append(
            (
                DifferenceKind.COLUMN_TYPE_MISMATCH,
                f"{source.data_type}/{source.udt_name}/{source.formatted_type}",
                f"{target.data_type}/{target.udt_name}/{target.formatted_type}",
                "Existing column types differ; manual review required.",
            )
        )
    if source.is_nullable != target.is_nullable:
        mismatches.append(
            (
                DifferenceKind.COLUMN_NULLABILITY_MISMATCH,
                str(source.is_nullable),
                str(target.is_nullable),
                "Existing column nullability differs; manual review required.",
            )
        )
    if source.default != target.default:
        mismatches.append(
            (
                DifferenceKind.COLUMN_DEFAULT_MISMATCH,
                str(source.default),
                str(target.default),
                "Existing column defaults differ; manual review required.",
            )
        )
    if source.is_identity != target.is_identity:
        mismatches.append(
            (
                DifferenceKind.COLUMN_IDENTITY_MISMATCH,
                str(source.is_identity),
                str(target.is_identity),
                "Existing column identity behavior differs; manual review required.",
            )
        )
    if source.is_generated != target.is_generated:
        mismatches.append(
            (
                DifferenceKind.COLUMN_GENERATED_MISMATCH,
                str(source.is_generated),
                str(target.is_generated),
                "Existing column generated behavior differs; manual review required.",
            )
        )
    return mismatches


def _column_value(column: ColumnSpec) -> str:
    return (
        f"{column.formatted_type or column.data_type}/{column.udt_name}; "
        f"nullable={column.is_nullable}; default={column.default}; "
        f"identity={column.is_identity}; generated={column.is_generated}"
    )


def _constraint_value(constraint: ConstraintSpec) -> str:
    return f"{constraint.kind}: {constraint.definition}"


def _index_value(index: IndexSpec) -> str:
    return (
        f"method={index.method}; unique={index.is_unique}; "
        f"primary={index.is_primary}; definition={index.definition}"
    )


def _fingerprint(
    source: SchemaSpec,
    target: SchemaSpec,
    operations: list[PlanOperation],
) -> str:
    payload = {
        "source": _spec_dict(source),
        "target": _spec_dict(target),
        "operations": [
            {
                "kind": operation.kind.value,
                "object_path": operation.object_path,
                "description": operation.description,
            }
            for operation in operations
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _spec_dict(spec: SchemaSpec) -> dict[str, object]:
    return {
        "schemas": sorted(spec.schemas),
        "tables": [
            {
                "schema": table.schema,
                "name": table.name,
                "kind": table.kind,
                "columns": [
                    {
                        "name": column.name,
                        "ordinal_position": column.ordinal_position,
                        "data_type": column.data_type,
                        "udt_name": column.udt_name,
                        "formatted_type": column.formatted_type,
                        "is_nullable": column.is_nullable,
                        "default": column.default,
                        "is_generated": column.is_generated,
                        "generation_expression": column.generation_expression,
                        "is_identity": column.is_identity,
                        "identity_generation": column.identity_generation,
                    }
                    for column in table.columns
                ],
                "constraints": [
                    {
                        "name": constraint.name,
                        "kind": constraint.kind,
                        "definition": constraint.definition,
                    }
                    for constraint in table.constraints
                ],
                "indexes": [
                    {
                        "name": index.name,
                        "is_unique": index.is_unique,
                        "is_primary": index.is_primary,
                        "method": index.method,
                        "definition": index.definition,
                    }
                    for index in table.indexes
                ],
            }
            for table in sorted(spec.tables, key=lambda item: (item.schema, item.name))
        ],
    }
