"""Approved ANALYZE and VACUUM maintenance workflows."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..domain.maintenance import (
    MaintenanceAuditRecord,
    MaintenanceImpact,
    MaintenanceOperation,
    MaintenancePermissionError,
    MaintenancePreview,
    MaintenanceResult,
    MaintenanceTableInfo,
    MaintenanceTableResult,
    MaintenanceUnsupportedError,
    MaintenanceValidationError,
)
from ..domain.metadata import MetadataSnapshot
from ..domain.profiles import ConnectionProfile, ProfileRole
from ..logging_setup import redact
from .maintenance_repository import MaintenanceRepository
from .metadata import load_metadata
from .postgres import build_connection_engine
from .profile_service import ProfileService
from .schema_ddl import quote_qualified

MaintenanceProgressCallback = Callable[[MaintenanceTableResult], None]


class MaintenanceService:
    """Preview and execute only approved non-destructive maintenance operations."""

    def __init__(
        self,
        profiles: ProfileService,
        repository: MaintenanceRepository,
    ) -> None:
        self._profiles = profiles
        self._repository = repository

    def discover_tables(self, target: ConnectionProfile) -> tuple[MaintenanceTableInfo, ...]:
        if target.role is not ProfileRole.TARGET:
            raise MaintenanceValidationError("Maintenance requires a target profile.")
        snapshot = load_metadata(target, self._profiles.get_saved_password(target.id))
        supported_keys = tuple(
            (table.schema, table.name) for table in snapshot.tables if table.kind == "table"
        )
        return self._selected_table_info(snapshot, supported_keys)

    def preview(
        self,
        target: ConnectionProfile,
        operation: MaintenanceOperation,
        selected_tables: tuple[tuple[str, str], ...],
    ) -> MaintenancePreview:
        self._validate_request(target, operation, selected_tables)
        snapshot = load_metadata(target, self._profiles.get_saved_password(target.id))
        tables = self._selected_table_info(snapshot, selected_tables)
        warnings = []
        if operation is MaintenanceOperation.VACUUM:
            warnings.append(
                "VACUUM can consume significant I/O and block conflicting DDL while running."
            )
        return MaintenancePreview(
            operation=operation,
            impact=(
                MaintenanceImpact.NON_DESTRUCTIVE
                if operation is MaintenanceOperation.ANALYZE
                else MaintenanceImpact.POTENTIALLY_DISRUPTIVE
            ),
            target_label=f"{target.display_name} [{target.role.value}]",
            tables=tables,
            warnings=tuple(warnings),
            generated_at=datetime.now(UTC),
        )

    def execute(
        self,
        target: ConnectionProfile,
        operation: MaintenanceOperation,
        selected_tables: tuple[tuple[str, str], ...],
        cancel_event: threading.Event | None = None,
        progress_callback: MaintenanceProgressCallback | None = None,
    ) -> MaintenanceResult:
        preview = self.preview(target, operation, selected_tables)
        started_at = datetime.now(UTC)
        audit = self._repository.create_audit(
            MaintenanceAuditRecord(
                id=uuid.uuid4().hex,
                operation=operation,
                target_profile_id=target.id,
                target_label=preview.target_label,
                object_scope=tuple(table.object_path for table in preview.tables),
                status="running",
                started_at=started_at,
                finished_at=None,
                completed_count=0,
                cancelled=False,
                error=None,
            )
        )

        engine = build_connection_engine(
            target,
            self._profiles.get_saved_password(target.id),
            read_only=False,
        )
        results: list[MaintenanceTableResult] = []
        error: str | None = None
        cancelled = False
        audit_finished = False

        try:
            connection = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
            with connection:
                self._verify_permissions(connection, preview.tables)
                for table in preview.tables:
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
                    try:
                        connection.execute(text(operation_sql(operation, table.schema, table.name)))
                    except Exception as exc:
                        failure = MaintenanceTableResult(
                            schema=table.schema,
                            name=table.name,
                            completed=False,
                            error=redact(str(exc)) or "Maintenance failed",
                        )
                        results.append(failure)
                        error = failure.error
                        if progress_callback is not None:
                            progress_callback(failure)
                        break

                    completed = MaintenanceTableResult(
                        schema=table.schema,
                        name=table.name,
                        completed=True,
                    )
                    results.append(completed)
                    if progress_callback is not None:
                        progress_callback(completed)
        except (
            MaintenancePermissionError,
            MaintenanceUnsupportedError,
            MaintenanceValidationError,
        ) as exc:
            self._repository.finish_audit(
                audit.id,
                status="failed",
                finished_at=datetime.now(UTC),
                completed_count=0,
                cancelled=False,
                error=redact(str(exc)) or "Maintenance failed",
            )
            audit_finished = True
            raise
        except Exception as exc:
            error = redact(str(exc)) or "Maintenance failed"
        finally:
            engine.dispose()

        finished_at = datetime.now(UTC)
        status = "completed"
        if cancelled:
            status = "cancelled"
        elif error is not None:
            status = "partial" if any(item.completed for item in results) else "failed"

        if not audit_finished:
            self._repository.finish_audit(
                audit.id,
                status=status,
                finished_at=finished_at,
                completed_count=sum(1 for item in results if item.completed),
                cancelled=cancelled,
                error=error,
            )
        return MaintenanceResult(
            ok=error is None and not cancelled,
            cancelled=cancelled,
            operation=operation,
            started_at=started_at,
            finished_at=finished_at,
            table_results=tuple(results),
            error=error,
        )

    def _validate_request(
        self,
        target: ConnectionProfile,
        operation: MaintenanceOperation,
        selected_tables: tuple[tuple[str, str], ...],
    ) -> None:
        if target.role is not ProfileRole.TARGET:
            raise MaintenanceValidationError("Maintenance requires a target profile.")
        if operation not in {MaintenanceOperation.ANALYZE, MaintenanceOperation.VACUUM}:
            raise MaintenanceUnsupportedError(f"Unsupported maintenance operation: {operation}")
        if not selected_tables:
            raise MaintenanceValidationError("Select at least one table.")

    def _selected_table_info(
        self,
        snapshot: MetadataSnapshot,
        selected_tables: tuple[tuple[str, str], ...],
    ) -> tuple[MaintenanceTableInfo, ...]:
        table_map = {(table.schema, table.name): table for table in snapshot.tables}
        selected = []
        for schema, name in selected_tables:
            table = table_map.get((schema, name))
            if table is None:
                raise MaintenanceValidationError(f"Table not found: {schema}.{name}")
            if table.kind != "table":
                raise MaintenanceUnsupportedError(
                    f"Only ordinary tables support maintenance: {schema}.{name}"
                )
            selected.append(
                MaintenanceTableInfo(
                    schema=table.schema,
                    name=table.name,
                    size_bytes=table.total_size_bytes,
                    live_rows=table.estimated_rows,
                    dead_rows=None,
                    last_analyze=None,
                    last_vacuum=None,
                )
            )
        return tuple(selected)

    @staticmethod
    def _verify_permissions(
        connection: Connection, tables: tuple[MaintenanceTableInfo, ...]
    ) -> None:
        read_only = connection.execute(
            text("SELECT current_setting('transaction_read_only')")
        ).scalar_one()
        if str(read_only).lower() in {"on", "true", "1"}:
            raise MaintenancePermissionError("Target connection is read-only.")

        for table in tables:
            allowed = connection.execute(
                text(
                    "SELECT pg_has_role(current_user, "
                    "(SELECT c.relowner FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = :schema AND c.relname = :table), 'USAGE')"
                ),
                {"schema": table.schema, "table": table.name},
            ).scalar_one()
            if not allowed:
                raise MaintenancePermissionError(
                    f"Target role cannot maintain {table.object_path}."
                )


def operation_sql(operation: MaintenanceOperation, schema: str, name: str) -> str:
    """Build whitelisted maintenance SQL for supported operations only."""

    relation = quote_qualified(schema, name)
    if operation is MaintenanceOperation.ANALYZE:
        return f"ANALYZE {relation}"
    if operation is MaintenanceOperation.VACUUM:
        return f"VACUUM {relation}"
    raise MaintenanceUnsupportedError(f"Unsupported maintenance operation: {operation}")
