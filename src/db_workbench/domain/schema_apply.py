"""Approved schema-application models and safety errors."""

from __future__ import annotations

from dataclasses import dataclass

from .schema_comparison import PlanOperationKind


class StalePlanError(RuntimeError):
    """Raised when compared metadata no longer matches the approved plan."""


class UnsupportedPlanError(RuntimeError):
    """Raised when a plan cannot be applied safely."""


class PlanPermissionError(RuntimeError):
    """Raised when the target role lacks required permissions."""


@dataclass(frozen=True, slots=True)
class PlannedStatement:
    kind: PlanOperationKind
    object_path: str
    sql: str


@dataclass(frozen=True, slots=True)
class SchemaApplyResult:
    ok: bool
    applied: tuple[PlannedStatement, ...] = ()
    error: str | None = None
    partial: bool = False
