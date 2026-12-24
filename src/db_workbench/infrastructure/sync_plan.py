"""Build safe transfer plans from read-only source and target metadata."""

from __future__ import annotations

from sqlalchemy import MetaData, Table, UniqueConstraint
from sqlalchemy.engine import Connection, Engine

from ..domain.data_sync import (
    SyncPreflight,
    SyncUnsupportedError,
    SyncValidationError,
    TableTransferSpec,
    UnsupportedTable,
    order_tables,
    validate_batch_size,
)
from ..domain.metadata import MetadataSnapshot, TableInfo
from ..domain.profiles import ConnectionProfile, ProfileRole
from .metadata import load_metadata
from .postgres import build_connection_engine


def build_sync_preflight(
    source: ConnectionProfile,
    source_password: str | None,
    target: ConnectionProfile,
    target_password: str | None,
    selected_tables: tuple[tuple[str, str], ...] | None = None,
    batch_size: int = 500,
) -> SyncPreflight:
    """Validate selected tables and return a dependency-ordered transfer plan."""

    validate_batch_size(batch_size)
    if source.role is not ProfileRole.SOURCE:
        raise SyncValidationError("Sync requires a source profile.")
    if target.role is not ProfileRole.TARGET:
        raise SyncValidationError("Sync requires a target profile.")

    source_snapshot = load_metadata(source, source_password)
    target_snapshot = load_metadata(target, target_password)
    if selected_tables is None:
        selected_tables = tuple((table.schema, table.name) for table in source_snapshot.tables)
    if not selected_tables:
        raise SyncValidationError("Select at least one table to transfer.")
    source_info = _table_info_map(source_snapshot)
    target_info = _table_info_map(target_snapshot)

    source_engine = build_connection_engine(source, source_password)
    target_engine = build_connection_engine(target, target_password)
    try:
        with (
            source_engine.connect() as source_connection,
            target_engine.connect() as target_connection,
        ):
            supported: list[TableTransferSpec] = []
            unsupported: list[UnsupportedTable] = []
            warnings: list[str] = []

            for schema, name in sorted(selected_tables):
                try:
                    spec = _build_table_spec(
                        schema=schema,
                        name=name,
                        source_engine=source_engine,
                        target_engine=target_engine,
                        source_connection=source_connection,
                        target_connection=target_connection,
                        source_info=source_info,
                        target_info=target_info,
                    )
                except SyncUnsupportedError as exc:
                    unsupported.append(UnsupportedTable(schema=schema, name=name, reason=str(exc)))
                else:
                    supported.append(spec)
                    warnings.extend(f"{spec.object_path}: {warning}" for warning in spec.warnings)
    finally:
        source_engine.dispose()
        target_engine.dispose()

    selected_keys = set(selected_tables)
    for spec in supported:
        for dependency in spec.dependencies:
            if dependency not in selected_keys:
                raise SyncValidationError(
                    f"{spec.object_path} depends on unselected table "
                    f"{dependency[0]}.{dependency[1]}"
                )

    return SyncPreflight(
        ordered_tables=order_tables(tuple(supported)),
        unsupported_tables=tuple(unsupported),
        warnings=tuple(dict.fromkeys(warnings)),
    )


def _table_info_map(snapshot: MetadataSnapshot) -> dict[tuple[str, str], TableInfo]:
    return {(table.schema, table.name): table for table in snapshot.tables}


def _build_table_spec(
    *,
    schema: str,
    name: str,
    source_engine: Engine,
    target_engine: Engine,
    source_connection: Connection,
    target_connection: Connection,
    source_info: dict[tuple[str, str], TableInfo],
    target_info: dict[tuple[str, str], TableInfo],
) -> TableTransferSpec:
    source_meta = source_info.get((schema, name))
    target_meta = target_info.get((schema, name))
    if source_meta is None:
        raise SyncUnsupportedError("Source table not found.")
    if target_meta is None:
        raise SyncUnsupportedError("Target table not found.")

    source_table = Table(name, MetaData(), schema=schema, autoload_with=source_connection)
    target_table = Table(name, MetaData(), schema=schema, autoload_with=target_connection)

    source_columns = {column.name: column for column in source_table.columns}
    target_columns = {column.name: column for column in target_table.columns}

    missing_target_columns = sorted(set(source_columns) - set(target_columns))
    if missing_target_columns:
        raise SyncUnsupportedError(
            "Target is missing source columns: " + ", ".join(missing_target_columns)
        )

    for column_name, source_column in source_columns.items():
        target_column = target_columns[column_name]
        source_type = source_column.type.compile(dialect=source_engine.dialect)
        target_type = target_column.type.compile(dialect=target_engine.dialect)
        if source_type != target_type:
            raise SyncUnsupportedError(
                f"Column type mismatch on {column_name}: {source_type} != {target_type}"
            )

    for column_name, target_column in target_columns.items():
        if column_name in source_columns:
            continue
        if not target_column.nullable and target_column.server_default is None:
            raise SyncUnsupportedError(
                f"Target-only column {column_name} is NOT NULL without a default."
            )

    source_meta_table = source_meta
    if source_meta_table.kind != "table":
        raise SyncUnsupportedError(f"Unsupported source relation kind: {source_meta_table.kind}")

    warnings: list[str] = []
    for column in source_meta_table.columns:
        if column.is_generated:
            raise SyncUnsupportedError(f"Generated column is not transferable: {column.name}")
        if column.data_type == "USER-DEFINED":
            raise SyncUnsupportedError(
                f"User-defined column type is not transferable: {column.name}"
            )
        if column.is_identity:
            warnings.append(
                f"identity column {column.name} is copied as a value; "
                "target sequences are not synchronized"
            )

    key_columns = _stable_key_columns(source_table)
    if not key_columns:
        raise SyncUnsupportedError("No supported non-null primary or unique key.")

    dependencies = _dependencies(source_table)
    return TableTransferSpec(
        schema=schema,
        name=name,
        columns=tuple(column.name for column in source_table.columns),
        key_columns=key_columns,
        dependencies=dependencies,
        warnings=tuple(warnings),
    )


def _stable_key_columns(source_table: Table) -> tuple[str, ...]:
    if source_table.primary_key and source_table.primary_key.columns:
        columns = tuple(column.name for column in source_table.primary_key.columns)
        if all(source_table.c[column].nullable is False for column in columns):
            return columns

    unique_options: list[tuple[str, ...]] = []
    for constraint in source_table.constraints:
        if not isinstance(constraint, UniqueConstraint):
            continue
        columns = tuple(column.name for column in constraint.columns)
        if columns and all(source_table.c[column].nullable is False for column in columns):
            unique_options.append(columns)

    if not unique_options:
        return ()
    return sorted(unique_options, key=lambda columns: (len(columns), columns))[0]


def _dependencies(source_table: Table) -> tuple[tuple[str, str], ...]:
    dependencies: set[tuple[str, str]] = set()
    for foreign_key in source_table.foreign_keys:
        target_fullname = getattr(foreign_key, "target_fullname", "")
        if not target_fullname:
            continue
        if "." in target_fullname:
            target_schema, target_table = target_fullname.split(".", 1)
        else:
            target_schema, target_table = source_table.schema or "public", target_fullname

        dependency = (target_schema, target_table)
        if dependency != (source_table.schema or "public", source_table.name):
            dependencies.add(dependency)

    return tuple(sorted(dependencies))
