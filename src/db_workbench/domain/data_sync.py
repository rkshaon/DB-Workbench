"""Data copy and synchronization models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SyncUnsupportedError(RuntimeError):
    """Raised when a table cannot be transferred safely."""


class SyncValidationError(RuntimeError):
    """Raised when a transfer request is invalid."""


class TableSyncState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True, slots=True)
class TableTransferSpec:
    schema: str
    name: str
    columns: tuple[str, ...]
    key_columns: tuple[str, ...]
    dependencies: tuple[tuple[str, str], ...]
    warnings: tuple[str, ...]

    @property
    def object_path(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class UnsupportedTable:
    schema: str
    name: str
    reason: str

    @property
    def object_path(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class SyncPreflight:
    ordered_tables: tuple[TableTransferSpec, ...]
    unsupported_tables: tuple[UnsupportedTable, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TableSyncProgress:
    schema: str
    name: str
    state: TableSyncState
    rows_read: int = 0
    rows_inserted: int = 0
    conflicts_skipped: int = 0
    batches_committed: int = 0
    error: str | None = None
    last_committed_key: tuple[object, ...] | None = None

    @property
    def object_path(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class SyncProgressEvent:
    table: TableSyncProgress
    total_tables: int
    completed_tables: int


@dataclass(frozen=True, slots=True)
class SyncResult:
    ok: bool
    cancelled: bool
    started_at: datetime
    finished_at: datetime
    table_results: tuple[TableSyncProgress, ...]
    error: str | None = None

    @property
    def committed_rows(self) -> int:
        return sum(result.rows_inserted for result in self.table_results)

    @property
    def skipped_conflicts(self) -> int:
        return sum(result.conflicts_skipped for result in self.table_results)


def order_tables(specs: tuple[TableTransferSpec, ...]) -> tuple[TableTransferSpec, ...]:
    """Order tables by foreign-key dependencies and reject cycles."""

    by_key = {(spec.schema, spec.name): spec for spec in specs}
    pending = set(by_key)
    ordered: list[TableTransferSpec] = []

    while pending:
        ready = sorted(
            (
                key
                for key in pending
                if all(dependency not in pending for dependency in by_key[key].dependencies)
            ),
            key=lambda key: (key[0], key[1]),
        )
        if not ready:
            cycle = ", ".join(f"{schema}.{name}" for schema, name in sorted(pending))
            raise SyncValidationError(f"Dependency cycle detected: {cycle}")

        for key in ready:
            ordered.append(by_key[key])
            pending.remove(key)

    return tuple(ordered)


def validate_batch_size(batch_size: int) -> int:
    if not 1 <= batch_size <= 10_000:
        raise SyncValidationError("Batch size must be between 1 and 10000")
    return batch_size
