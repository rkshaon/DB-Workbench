"""Generate conservative DDL for approved additive schema plans."""

from __future__ import annotations

from ..domain.schema_apply import PlannedStatement, UnsupportedPlanError
from ..domain.schema_comparison import (
    ColumnSpec,
    IndexSpec,
    PlanOperation,
    PlanOperationKind,
    SchemaComparison,
    SchemaSpec,
    TableSpec,
)

_SAFE_CONSTRAINT_KINDS = frozenset({"primary key", "unique"})
_SAFE_INDEX_METHODS = frozenset({"btree", "hash", "gin", "gist", "brin"})
_VOLATILE_DEFAULT_TOKENS = (
    "now(",
    "current_",
    "nextval(",
    "random(",
    "gen_random_uuid(",
    "clock_timestamp(",
)


def build_plan_ddl(
    comparison: SchemaComparison,
    source: SchemaSpec,
    target: SchemaSpec,
) -> tuple[PlannedStatement, ...]:
    """Build all statements before any DDL executes."""

    statements: list[PlannedStatement] = []
    for operation in comparison.operations:
        statements.extend(_operation_ddl(operation, source, target))
    return tuple(statements)


def _operation_ddl(
    operation: PlanOperation,
    source: SchemaSpec,
    target: SchemaSpec,
) -> list[PlannedStatement]:
    if operation.kind is PlanOperationKind.CREATE_SCHEMA:
        schema_name = operation.object_path
        if schema_name in target.schemas:
            raise UnsupportedPlanError(f"Schema already exists: {schema_name}")
        return [
            PlannedStatement(
                kind=operation.kind,
                object_path=operation.object_path,
                sql=f"CREATE SCHEMA {quote_identifier(schema_name)}",
            )
        ]

    if operation.kind is PlanOperationKind.CREATE_TABLE:
        return _create_table_ddl(operation, source, target)

    if operation.kind is PlanOperationKind.ADD_COLUMN:
        return _add_column_ddl(operation, source, target)

    if operation.kind is PlanOperationKind.CREATE_INDEX:
        return _create_index_ddl(operation, source, target)

    raise UnsupportedPlanError(f"Unsupported plan operation: {operation.kind}")


def _create_table_ddl(
    operation: PlanOperation,
    source: SchemaSpec,
    target: SchemaSpec,
) -> list[PlannedStatement]:
    table = _find_table(source, operation.object_path)
    if table.kind != "table":
        raise UnsupportedPlanError(f"Only ordinary tables can be created: {table.kind}")
    if _find_table_optional(target, operation.object_path) is not None:
        raise UnsupportedPlanError(f"Target table already exists: {operation.object_path}")

    unsupported_constraints = [
        constraint
        for constraint in table.constraints
        if constraint.kind not in _SAFE_CONSTRAINT_KINDS
    ]
    if unsupported_constraints:
        raise UnsupportedPlanError(
            f"Unsupported constraints on {operation.object_path}: "
            + ", ".join(constraint.name for constraint in unsupported_constraints)
        )

    column_definitions = [_column_definition(column) for column in table.columns]
    column_definitions.extend(
        f"CONSTRAINT {quote_identifier(constraint.name)} {constraint.definition}"
        for constraint in table.constraints
    )

    statements = [
        PlannedStatement(
            kind=operation.kind,
            object_path=operation.object_path,
            sql=(
                f"CREATE TABLE {quote_qualified(table.schema, table.name)} "
                f"({', '.join(column_definitions)})"
            ),
        )
    ]

    for index in table.indexes:
        if index.is_primary or index.is_unique:
            continue
        _validate_index(index)
        statements.append(
            PlannedStatement(
                kind=PlanOperationKind.CREATE_INDEX,
                object_path=f"{table.schema}.{table.name}.{index.name}",
                sql=_index_ddl(index),
            )
        )

    return statements


def _add_column_ddl(
    operation: PlanOperation,
    source: SchemaSpec,
    target: SchemaSpec,
) -> list[PlannedStatement]:
    table_path, column_name = _split_column_path(operation.object_path)
    source_table = _find_table(source, table_path)
    target_table = _find_table(target, table_path)
    column = _find_column(source_table, column_name)

    if _find_column_optional(target_table, column_name) is not None:
        raise UnsupportedPlanError(f"Target column already exists: {operation.object_path}")
    if column.is_generated or column.is_identity:
        raise UnsupportedPlanError(
            f"Generated/identity columns cannot be added: {operation.object_path}"
        )
    if column.default is not None and _is_volatile_default(column.default):
        raise UnsupportedPlanError(f"Volatile defaults cannot be added: {operation.object_path}")
    if not column.is_nullable and column.default is None:
        raise UnsupportedPlanError(
            f"NOT NULL columns need a supported default: {operation.object_path}"
        )

    return [
        PlannedStatement(
            kind=operation.kind,
            object_path=operation.object_path,
            sql=(
                f"ALTER TABLE {quote_qualified(target_table.schema, target_table.name)} "
                f"ADD COLUMN {_column_definition(column)}"
            ),
        )
    ]


def _create_index_ddl(
    operation: PlanOperation,
    source: SchemaSpec,
    target: SchemaSpec,
) -> list[PlannedStatement]:
    table_path, index_name = _split_index_path(operation.object_path)
    source_table = _find_table(source, table_path)
    target_table = _find_table(target, table_path)
    index = _find_index(source_table, index_name)

    if _find_index_optional(target_table, index_name) is not None:
        raise UnsupportedPlanError(f"Target index already exists: {operation.object_path}")
    _validate_index(index)

    return [
        PlannedStatement(
            kind=operation.kind,
            object_path=operation.object_path,
            sql=_index_ddl(index),
        )
    ]


def _column_definition(column: ColumnSpec) -> str:
    if column.is_generated:
        raise UnsupportedPlanError(f"Generated columns are not supported: {column.name}")
    if column.data_type == "USER-DEFINED" or not _safe_sql_fragment(column.formatted_type):
        raise UnsupportedPlanError(f"Unsupported column type: {column.name}")

    definition = f"{quote_identifier(column.name)} {column.formatted_type}"
    if not column.is_nullable:
        definition += " NOT NULL"

    if column.default is not None:
        if not _safe_sql_fragment(column.default) or _is_volatile_default(column.default):
            raise UnsupportedPlanError(f"Unsupported default expression: {column.name}")
        definition += f" DEFAULT {column.default}"

    if column.is_identity:
        if column.identity_generation == "ALWAYS":
            definition += " GENERATED ALWAYS AS IDENTITY"
        elif column.identity_generation == "BY DEFAULT":
            definition += " GENERATED BY DEFAULT AS IDENTITY"
        else:
            raise UnsupportedPlanError(f"Unsupported identity behavior: {column.name}")

    return definition


def _index_ddl(index: IndexSpec) -> str:
    _validate_index(index)
    if not _safe_sql_fragment(index.definition):
        raise UnsupportedPlanError(f"Unsupported index definition: {index.name}")
    return index.definition


def _validate_index(index: IndexSpec) -> None:
    if index.is_unique or index.is_primary:
        raise UnsupportedPlanError(f"Unique/primary indexes require manual review: {index.name}")
    if index.method not in _SAFE_INDEX_METHODS:
        raise UnsupportedPlanError(f"Unsupported index method: {index.method}")


def _find_table(spec: SchemaSpec, object_path: str) -> TableSpec:
    table = _find_table_optional(spec, object_path)
    if table is None:
        raise UnsupportedPlanError(f"Table not found in comparison: {object_path}")
    return table


def _find_table_optional(spec: SchemaSpec, object_path: str) -> TableSpec | None:
    matches = [table for table in spec.tables if f"{table.schema}.{table.name}" == object_path]
    if len(matches) > 1:
        raise UnsupportedPlanError(f"Ambiguous table path: {object_path}")
    return matches[0] if matches else None


def _find_column(table: TableSpec, column_name: str) -> ColumnSpec:
    column = _find_column_optional(table, column_name)
    if column is None:
        raise UnsupportedPlanError(f"Column not found: {table.schema}.{table.name}.{column_name}")
    return column


def _find_column_optional(table: TableSpec, column_name: str) -> ColumnSpec | None:
    return next((column for column in table.columns if column.name == column_name), None)


def _find_index(table: TableSpec, index_name: str) -> IndexSpec:
    index = _find_index_optional(table, index_name)
    if index is None:
        raise UnsupportedPlanError(f"Index not found: {table.schema}.{table.name}.{index_name}")
    return index


def _find_index_optional(table: TableSpec, index_name: str) -> IndexSpec | None:
    return next((index for index in table.indexes if index.name == index_name), None)


def _split_column_path(object_path: str) -> tuple[str, str]:
    schema, table, column = object_path.split(".", 2)
    return f"{schema}.{table}", column


def _split_index_path(object_path: str) -> tuple[str, str]:
    schema, table, index = object_path.split(".", 2)
    return f"{schema}.{table}", index


def _is_volatile_default(default: str) -> bool:
    normalized = default.lower()
    return any(token in normalized for token in _VOLATILE_DEFAULT_TOKENS)


def _safe_sql_fragment(value: str) -> bool:
    return bool(value) and not any(token in value for token in (";", "--", "/*", "*/"))


def quote_identifier(value: str) -> str:
    if not value or "\x00" in value:
        raise UnsupportedPlanError("Invalid SQL identifier")
    return '"' + value.replace('"', '""') + '"'


def quote_qualified(schema: str, name: str) -> str:
    return f"{quote_identifier(schema)}.{quote_identifier(name)}"
