"""Approved schema application workflow."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..domain.profiles import ConnectionProfile, ProfileRole
from ..domain.schema_apply import (
    PlannedStatement,
    PlanPermissionError,
    SchemaApplyResult,
    StalePlanError,
    UnsupportedPlanError,
)
from ..domain.schema_comparison import (
    PlanOperationKind,
    compare_schemas,
    schema_spec_from_snapshot,
)
from ..logging_setup import redact
from .metadata import load_metadata
from .postgres import build_connection_engine
from .schema_ddl import build_plan_ddl


def apply_schema_changes(
    source: ConnectionProfile,
    source_password: str | None,
    target: ConnectionProfile,
    target_password: str | None,
    approved_fingerprint: str,
) -> SchemaApplyResult:
    """Revalidate and apply an approved additive schema plan to the target."""

    if source.role is not ProfileRole.SOURCE:
        raise UnsupportedPlanError("Schema application requires a source profile.")
    if target.role is not ProfileRole.TARGET:
        raise UnsupportedPlanError("Schema application requires a target profile.")

    source_snapshot = load_metadata(source, source_password)
    target_snapshot = load_metadata(target, target_password)
    source_spec = schema_spec_from_snapshot(source_snapshot)
    target_spec = schema_spec_from_snapshot(target_snapshot)
    comparison = compare_schemas(
        source=source_spec,
        target=target_spec,
        source_label=f"{source.display_name} [{source.role.value}]",
        target_label=f"{target.display_name} [{target.role.value}]",
    )

    if comparison.fingerprint != approved_fingerprint:
        raise StalePlanError("Schema changed after the plan was approved.")
    if comparison.unsupported_differences:
        raise UnsupportedPlanError(
            "Unsupported differences remain; review the comparison before applying."
        )

    statements = build_plan_ddl(comparison, source_spec, target_spec)
    if not statements:
        return SchemaApplyResult(ok=True)

    engine = build_connection_engine(target, target_password, read_only=False)
    applied: list[PlannedStatement] = []
    try:
        with engine.connect() as connection:
            _verify_target_permissions(connection, statements)

        for statement in statements:
            with engine.begin() as connection:
                connection.execute(text(statement.sql))
            applied.append(statement)
    except (PlanPermissionError, StalePlanError, UnsupportedPlanError):
        raise
    except Exception as exc:
        return SchemaApplyResult(
            ok=False,
            applied=tuple(applied),
            error=redact(str(exc)) or "Schema application failed",
            partial=bool(applied),
        )
    finally:
        engine.dispose()

    return SchemaApplyResult(ok=True, applied=tuple(applied))


def _verify_target_permissions(
    connection: Connection,
    statements: tuple[PlannedStatement, ...],
) -> None:
    identity = connection.execute(
        text("SELECT current_user, current_database(), current_setting('transaction_read_only')")
    ).one()
    if str(identity[2]).lower() in {"on", "true", "1"}:
        raise PlanPermissionError("Target connection is read-only.")

    created_schemas = {
        statement.object_path
        for statement in statements
        if statement.kind is PlanOperationKind.CREATE_SCHEMA
    }
    created_tables = {
        statement.object_path
        for statement in statements
        if statement.kind is PlanOperationKind.CREATE_TABLE
    }

    for statement in statements:
        if statement.kind is PlanOperationKind.CREATE_SCHEMA:
            allowed = connection.execute(
                text("SELECT has_database_privilege(current_user, current_database(), 'CREATE')")
            ).scalar_one()
            if not allowed:
                raise PlanPermissionError("Target role cannot create schemas.")
            continue

        schema_name, table_name = _split_table_path(statement)
        if statement.kind is PlanOperationKind.CREATE_TABLE:
            if schema_name in created_schemas:
                continue
            allowed = connection.execute(
                text("SELECT has_schema_privilege(current_user, :schema, 'CREATE')"),
                {"schema": schema_name},
            ).scalar_one()
            if not allowed:
                raise PlanPermissionError(f"Target role cannot create tables in {schema_name}.")
            continue

        table_path = f"{schema_name}.{table_name}"
        if statement.kind is PlanOperationKind.CREATE_INDEX and table_path in created_tables:
            continue

        owner_allowed = connection.execute(
            text(
                "SELECT pg_has_role(current_user, "
                "(SELECT c.relowner FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :schema AND c.relname = :table), 'USAGE')"
            ),
            {"schema": schema_name, "table": table_name},
        ).scalar_one()
        if not owner_allowed:
            raise PlanPermissionError(
                f"Target role does not own {table_path}; DDL cannot be applied safely."
            )


def _split_table_path(statement: PlannedStatement) -> tuple[str, str]:
    parts = statement.object_path.split(".", 2)
    if len(parts) < 2:
        raise UnsupportedPlanError(f"Invalid operation path: {statement.object_path}")
    return parts[0], parts[1]
