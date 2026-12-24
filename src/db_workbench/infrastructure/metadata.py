"""Read-only PostgreSQL metadata collection."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, MetaData, Table, func, select, text
from sqlalchemy.engine import Connection

from ..domain.metadata import (
    ColumnInfo,
    ConstraintInfo,
    DatabaseOverview,
    IndexInfo,
    MetadataSnapshot,
    SchemaInfo,
    TableInfo,
    UnsupportedFeatureError,
)
from ..domain.permissions import PermissionDiagnostics
from ..domain.profiles import ConnectionProfile
from ..logging_setup import safe_exception_message
from .postgres import build_connection_engine

_SUPPORTED_RELATION_KINDS = {
    "r": "table",
    "p": "partitioned table",
    "v": "view",
    "m": "materialized view",
    "f": "foreign table",
}
_EXACT_COUNT_RELATION_KINDS = {"r", "p"}


class CatalogRows:
    """Raw catalog rows shared by snapshot builders and tests."""

    def __init__(
        self,
        overview: dict[str, Any],
        permissions: dict[str, Any],
        schemas: list[dict[str, Any]],
        relations: list[dict[str, Any]],
        columns: list[dict[str, Any]],
        constraints: list[dict[str, Any]],
        indexes: list[dict[str, Any]],
    ) -> None:
        self.overview = overview
        self.permissions = permissions
        self.schemas = schemas
        self.relations = relations
        self.columns = columns
        self.constraints = constraints
        self.indexes = indexes


def load_metadata(
    profile: ConnectionProfile,
    password: str | None,
    timeout: int = 30,
) -> MetadataSnapshot:
    """Collect read-only metadata for a connection profile."""

    engine: Engine | None = None
    try:
        engine = build_connection_engine(profile, password, timeout)
        with engine.connect() as connection:
            rows = _fetch_catalog_rows(connection)
    except Exception as exc:
        raise RuntimeError(safe_exception_message(exc, "Unable to load metadata")) from None
    finally:
        if engine is not None:
            engine.dispose()

    return build_snapshot(rows)


def exact_row_count(
    profile: ConnectionProfile,
    password: str | None,
    schema: str,
    table: str,
    timeout: int = 30,
) -> int:
    """Run an explicit, potentially expensive exact row count."""

    engine: Engine | None = None
    try:
        engine = build_connection_engine(profile, password, timeout)
        with engine.connect() as connection:
            relation_kind = connection.execute(
                text(
                    "SELECT c.relkind FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = :schema AND c.relname = :table"
                ),
                {"schema": schema, "table": table},
            ).scalar_one_or_none()
            if relation_kind not in _EXACT_COUNT_RELATION_KINDS:
                raise UnsupportedFeatureError(
                    f"Exact row counts are not supported for {schema}.{table}"
                )

            reflected = Table(table, MetaData(), schema=schema, autoload_with=connection)
            return int(connection.execute(select(func.count()).select_from(reflected)).scalar_one())
    except UnsupportedFeatureError:
        raise
    except Exception as exc:
        raise RuntimeError(safe_exception_message(exc, "Unable to count rows")) from None
    finally:
        if engine is not None:
            engine.dispose()


def build_snapshot(rows: CatalogRows) -> MetadataSnapshot:
    overview = DatabaseOverview(
        current_user=str(rows.overview["current_user"]),
        session_user=str(rows.overview["session_user"]),
        current_database=str(rows.overview["current_database"]),
        server_version=str(rows.overview["server_version"]),
        server_address=(
            str(rows.overview["server_address"])
            if rows.overview.get("server_address") is not None
            else None
        ),
        server_port=(
            int(rows.overview["server_port"])
            if rows.overview.get("server_port") is not None
            else None
        ),
        transaction_read_only=str(rows.overview["transaction_read_only"]).lower()
        in {"on", "true", "1"},
        database_size_bytes=_optional_int(rows.overview.get("database_size_bytes")),
    )

    schemas = [
        SchemaInfo(
            name=str(row["name"]),
            size_bytes=_optional_int(row.get("size_bytes")),
        )
        for row in rows.schemas
    ]

    columns_by_table: dict[tuple[str, str], list[ColumnInfo]] = defaultdict(list)
    for row in rows.columns:
        columns_by_table[(str(row["schema"]), str(row["table"]))].append(
            ColumnInfo(
                name=str(row["name"]),
                ordinal_position=int(row["ordinal_position"]),
                data_type=str(row["data_type"]),
                udt_name=str(row["udt_name"]) if row.get("udt_name") is not None else None,
                formatted_type=str(row.get("formatted_type") or row["data_type"]),
                is_nullable=str(row["is_nullable"]).upper() == "YES",
                default=str(row["default"]) if row.get("default") is not None else None,
                is_generated=str(row["is_generated"]).upper() == "ALWAYS",
                generation_expression=(
                    str(row["generation_expression"])
                    if row.get("generation_expression") is not None
                    else None
                ),
                is_identity=str(row["is_identity"]).upper() == "YES",
                identity_generation=(
                    str(row["identity_generation"])
                    if row.get("identity_generation") is not None
                    else None
                ),
            )
        )

    constraints_by_table: dict[tuple[str, str], list[ConstraintInfo]] = defaultdict(list)
    for row in rows.constraints:
        constraints_by_table[(str(row["schema"]), str(row["table"]))].append(
            ConstraintInfo(
                name=str(row["name"]),
                kind=_constraint_kind(str(row["kind"])),
                definition=str(row["definition"]),
            )
        )

    indexes_by_table: dict[tuple[str, str], list[IndexInfo]] = defaultdict(list)
    for row in rows.indexes:
        indexes_by_table[(str(row["schema"]), str(row["table"]))].append(
            IndexInfo(
                name=str(row["name"]),
                is_unique=bool(row["is_unique"]),
                is_primary=bool(row["is_primary"]),
                method=str(row["method"]),
                size_bytes=_optional_int(row.get("size_bytes")),
                definition=str(row["definition"]),
            )
        )

    tables: list[TableInfo] = []
    for row in rows.relations:
        key = (str(row["schema"]), str(row["table"]))
        relkind = str(row["kind"])
        unsupported_notes: list[str] = []
        if relkind not in _SUPPORTED_RELATION_KINDS:
            unsupported_notes.append(f"Unsupported relation kind: {relkind}")
        if relkind == "p":
            unsupported_notes.append("Partitioned table sizes include child partitions.")
        if relkind == "f":
            unsupported_notes.append("Foreign table metadata may be incomplete.")
        if any(
            column.udt_name and column.data_type == "USER-DEFINED"
            for column in columns_by_table[key]
        ):
            unsupported_notes.append("User-defined column types require manual review.")

        estimated_rows = _optional_int(row.get("estimated_rows"))
        if relkind not in _EXACT_COUNT_RELATION_KINDS or (
            estimated_rows is not None and estimated_rows < 0
        ):
            estimated_rows = None

        tables.append(
            TableInfo(
                schema=key[0],
                name=key[1],
                kind=_SUPPORTED_RELATION_KINDS.get(relkind, relkind),
                estimated_rows=estimated_rows,
                exact_rows=None,
                table_size_bytes=_optional_int(row.get("table_size_bytes")),
                index_size_bytes=_optional_int(row.get("index_size_bytes")),
                total_size_bytes=_optional_int(row.get("total_size_bytes")),
                columns=tuple(
                    sorted(columns_by_table[key], key=lambda item: item.ordinal_position)
                ),
                constraints=tuple(sorted(constraints_by_table[key], key=lambda item: item.name)),
                indexes=tuple(sorted(indexes_by_table[key], key=lambda item: item.name)),
                unsupported_notes=tuple(unsupported_notes),
            )
        )

    return MetadataSnapshot(
        overview=overview,
        permissions=PermissionDiagnostics(
            role=str(rows.permissions["role"]),
            is_superuser=bool(rows.permissions["is_superuser"]),
            can_create_databases=bool(rows.permissions["can_create_databases"]),
            can_create_roles=bool(rows.permissions["can_create_roles"]),
            is_replication=bool(rows.permissions["is_replication"]),
            can_bypass_rls=bool(rows.permissions["can_bypass_rls"]),
            can_connect=bool(rows.permissions["can_connect"]),
            can_create_schema=bool(rows.permissions["can_create_schema"]),
        ),
        schemas=tuple(sorted(schemas, key=lambda item: item.name)),
        tables=tuple(sorted(tables, key=lambda item: (item.schema, item.name))),
        collected_at=datetime.now(UTC),
    )


def _fetch_catalog_rows(connection: Connection) -> CatalogRows:
    overview = dict(
        connection.execute(
            text(
                "SELECT current_user AS current_user, session_user AS session_user, "
                "current_database() AS current_database, version() AS server_version, "
                "inet_server_addr()::text AS server_address, inet_server_port() AS server_port, "
                "current_setting('transaction_read_only') AS transaction_read_only, "
                "pg_database_size(current_database()) AS database_size_bytes"
            )
        )
        .mappings()
        .one()
    )

    schemas = [
        dict(row)
        for row in connection.execute(
            text(
                "SELECT n.nspname AS name, "
                "COALESCE(SUM(pg_total_relation_size(c.oid)), 0) AS size_bytes "
                "FROM pg_namespace n "
                "LEFT JOIN pg_class c ON c.relnamespace = n.oid "
                "AND c.relkind IN ('r','p','i','m') "
                "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                "GROUP BY n.nspname ORDER BY n.nspname"
            )
        )
        .mappings()
        .all()
    ]

    permissions = dict(
        connection.execute(
            text(
                "SELECT current_user AS role, "
                "r.rolsuper AS is_superuser, r.rolcreatedb AS can_create_databases, "
                "r.rolcreaterole AS can_create_roles, r.rolreplication AS is_replication, "
                "r.rolbypassrls AS can_bypass_rls, "
                "has_database_privilege(current_user, current_database(), 'CONNECT') "
                "AS can_connect, "
                "has_schema_privilege(current_user, 'public', 'CREATE') AS can_create_schema "
                "FROM pg_roles r WHERE r.rolname = current_user"
            )
        )
        .mappings()
        .one()
    )

    relations = [
        dict(row)
        for row in connection.execute(
            text(
                "SELECT n.nspname AS schema, c.relname AS table, c.relkind AS kind, "
                "CASE WHEN c.relkind IN ('r','p') THEN c.reltuples::bigint END AS estimated_rows, "
                "pg_table_size(c.oid) AS table_size_bytes, "
                "pg_indexes_size(c.oid) AS index_size_bytes, "
                "pg_total_relation_size(c.oid) AS total_size_bytes "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                "AND c.relkind IN ('r','p','v','m','f') "
                "ORDER BY n.nspname, c.relname"
            )
        )
        .mappings()
        .all()
    ]

    columns = [
        dict(row)
        for row in connection.execute(
            text(
                "SELECT ic.table_schema AS schema, ic.table_name AS table, "
                "ic.column_name AS name, ic.ordinal_position AS ordinal_position, "
                "ic.data_type AS data_type, ic.udt_name AS udt_name, "
                "format_type(a.atttypid, a.atttypmod) AS formatted_type, "
                "ic.is_nullable AS is_nullable, ic.column_default AS default, "
                "ic.is_generated AS is_generated, "
                "ic.generation_expression AS generation_expression, "
                "ic.is_identity AS is_identity, "
                "ic.identity_generation AS identity_generation "
                "FROM information_schema.columns ic "
                "JOIN pg_namespace n ON n.nspname = ic.table_schema "
                "JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = ic.table_name "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = ic.column_name "
                "WHERE ic.table_schema NOT LIKE 'pg_%' "
                "AND ic.table_schema <> 'information_schema' "
                "AND a.attnum > 0 "
                "ORDER BY ic.table_schema, ic.table_name, ic.ordinal_position"
            )
        )
        .mappings()
        .all()
    ]

    constraints = [
        dict(row)
        for row in connection.execute(
            text(
                "SELECT n.nspname AS schema, c.relname AS table, con.conname AS name, "
                "con.contype AS kind, pg_get_constraintdef(con.oid) AS definition "
                "FROM pg_constraint con "
                "JOIN pg_class c ON c.oid = con.conrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                "ORDER BY n.nspname, c.relname, con.conname"
            )
        )
        .mappings()
        .all()
    ]

    indexes = [
        dict(row)
        for row in connection.execute(
            text(
                "SELECT n.nspname AS schema, t.relname AS table, i.relname AS name, "
                "ix.indisunique AS is_unique, ix.indisprimary AS is_primary, "
                "am.amname AS method, pg_relation_size(i.oid) AS size_bytes, "
                "pg_get_indexdef(i.oid) AS definition "
                "FROM pg_index ix "
                "JOIN pg_class i ON i.oid = ix.indexrelid "
                "JOIN pg_class t ON t.oid = ix.indrelid "
                "JOIN pg_namespace n ON n.oid = t.relnamespace "
                "JOIN pg_am am ON am.oid = i.relam "
                "WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                "ORDER BY n.nspname, t.relname, i.relname"
            )
        )
        .mappings()
        .all()
    ]

    return CatalogRows(
        overview=overview,
        permissions=permissions,
        schemas=schemas,
        relations=relations,
        columns=columns,
        constraints=constraints,
        indexes=indexes,
    )


def _constraint_kind(value: str) -> str:
    return {
        "p": "primary key",
        "u": "unique",
        "f": "foreign key",
        "c": "check",
        "x": "exclusion",
    }.get(value, value)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    return int(str(value))
