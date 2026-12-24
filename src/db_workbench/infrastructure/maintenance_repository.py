"""SQLite persistence for maintenance audit records."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    insert,
    select,
    update,
)
from sqlalchemy.engine import RowMapping

from ..domain.maintenance import MaintenanceAuditRecord, MaintenanceOperation

metadata = MetaData()

maintenance_audits = Table(
    "maintenance_audits",
    metadata,
    Column("id", String(length=36), nullable=False),
    Column("operation", String(length=32), nullable=False),
    Column("target_profile_id", String(length=36), nullable=False),
    Column("target_label", String(length=255), nullable=False),
    Column("object_scope", Text, nullable=False),
    Column("status", String(length=32), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("completed_count", Integer, nullable=False),
    Column("cancelled", Integer, nullable=False),
    Column("error", Text, nullable=True),
    PrimaryKeyConstraint("id", name="pk_maintenance_audits"),
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("Expected datetime value")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class MaintenanceRepository:
    """Local metadata repository for maintenance audit records."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create_audit(self, record: MaintenanceAuditRecord) -> MaintenanceAuditRecord:
        with self._engine.begin() as connection:
            connection.execute(
                insert(maintenance_audits).values(
                    id=record.id,
                    operation=record.operation.value,
                    target_profile_id=record.target_profile_id,
                    target_label=record.target_label,
                    object_scope=json.dumps(record.object_scope),
                    status=record.status,
                    started_at=record.started_at,
                    finished_at=record.finished_at,
                    completed_count=record.completed_count,
                    cancelled=int(record.cancelled),
                    error=record.error,
                )
            )
        return self.get_audit(record.id)

    def finish_audit(
        self,
        audit_id: str,
        *,
        status: str,
        finished_at: datetime | None = None,
        completed_count: int = 0,
        cancelled: bool = False,
        error: str | None = None,
    ) -> MaintenanceAuditRecord:
        self.get_audit(audit_id)
        with self._engine.begin() as connection:
            connection.execute(
                update(maintenance_audits)
                .where(maintenance_audits.c.id == audit_id)
                .values(
                    status=status,
                    finished_at=finished_at or _utc_now(),
                    completed_count=completed_count,
                    cancelled=int(cancelled),
                    error=error,
                )
            )
        return self.get_audit(audit_id)

    def get_audit(self, audit_id: str) -> MaintenanceAuditRecord:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(maintenance_audits).where(maintenance_audits.c.id == audit_id)
                )
                .mappings()
                .first()
            )
        if row is None:
            raise KeyError(audit_id)
        return self._to_record(row)

    def list_audits(self, limit: int = 100) -> list[MaintenanceAuditRecord]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(maintenance_audits)
                    .order_by(maintenance_audits.c.started_at.desc())
                    .limit(limit)
                )
                .mappings()
                .all()
            )
        return [self._to_record(row) for row in rows]

    @staticmethod
    def _to_record(row: RowMapping) -> MaintenanceAuditRecord:
        return MaintenanceAuditRecord(
            id=str(row["id"]),
            operation=MaintenanceOperation(str(row["operation"])),
            target_profile_id=str(row["target_profile_id"]),
            target_label=str(row["target_label"]),
            object_scope=tuple(str(item) for item in json.loads(str(row["object_scope"]))),
            status=str(row["status"]),
            started_at=_as_utc(row["started_at"]),
            finished_at=_as_utc(row["finished_at"]) if row["finished_at"] is not None else None,
            completed_count=int(row["completed_count"]),
            cancelled=bool(int(row["cancelled"])),
            error=str(row["error"]) if row["error"] is not None else None,
        )
