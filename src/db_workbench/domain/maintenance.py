"""Approved maintenance-operation models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class MaintenanceOperation(StrEnum):
    ANALYZE = "analyze"
    VACUUM = "vacuum"


class MaintenanceImpact(StrEnum):
    NON_DESTRUCTIVE = "non_destructive"
    POTENTIALLY_DISRUPTIVE = "potentially_disruptive"


class MaintenanceUnsupportedError(RuntimeError):
    """Raised when a maintenance request is not supported."""


class MaintenanceValidationError(RuntimeError):
    """Raised when a maintenance request is invalid."""


class MaintenancePermissionError(RuntimeError):
    """Raised when the target role lacks maintenance privileges."""


@dataclass(frozen=True, slots=True)
class MaintenanceTableInfo:
    schema: str
    name: str
    size_bytes: int | None
    live_rows: int | None
    dead_rows: int | None
    last_analyze: datetime | None
    last_vacuum: datetime | None

    @property
    def object_path(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class MaintenancePreview:
    operation: MaintenanceOperation
    impact: MaintenanceImpact
    target_label: str
    tables: tuple[MaintenanceTableInfo, ...]
    warnings: tuple[str, ...]
    generated_at: datetime


@dataclass(frozen=True, slots=True)
class MaintenanceTableResult:
    schema: str
    name: str
    completed: bool
    error: str | None = None

    @property
    def object_path(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class MaintenanceResult:
    ok: bool
    cancelled: bool
    operation: MaintenanceOperation
    started_at: datetime
    finished_at: datetime
    table_results: tuple[MaintenanceTableResult, ...]
    error: str | None = None

    @property
    def completed_count(self) -> int:
        return sum(1 for table in self.table_results if table.completed)


@dataclass(frozen=True, slots=True)
class MaintenanceAuditRecord:
    id: str
    operation: MaintenanceOperation
    target_profile_id: str
    target_label: str
    object_scope: tuple[str, ...]
    status: str
    started_at: datetime
    finished_at: datetime | None
    completed_count: int
    cancelled: bool
    error: str | None
