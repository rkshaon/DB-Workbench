"""Read-only PostgreSQL metadata models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .permissions import PermissionDiagnostics


class UnsupportedFeatureError(RuntimeError):
    """Raised when a metadata operation cannot be performed safely."""


@dataclass(frozen=True, slots=True)
class DatabaseOverview:
    current_user: str
    session_user: str
    current_database: str
    server_version: str
    server_address: str | None
    server_port: int | None
    transaction_read_only: bool
    database_size_bytes: int | None


@dataclass(frozen=True, slots=True)
class SchemaInfo:
    name: str
    size_bytes: int | None


@dataclass(frozen=True, slots=True)
class ColumnInfo:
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
class ConstraintInfo:
    name: str
    kind: str
    definition: str


@dataclass(frozen=True, slots=True)
class IndexInfo:
    name: str
    is_unique: bool
    is_primary: bool
    method: str
    size_bytes: int | None
    definition: str


@dataclass(frozen=True, slots=True)
class TableInfo:
    schema: str
    name: str
    kind: str
    estimated_rows: int | None
    exact_rows: int | None
    table_size_bytes: int | None
    index_size_bytes: int | None
    total_size_bytes: int | None
    columns: tuple[ColumnInfo, ...]
    constraints: tuple[ConstraintInfo, ...]
    indexes: tuple[IndexInfo, ...]
    unsupported_notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MetadataSnapshot:
    overview: DatabaseOverview
    permissions: PermissionDiagnostics
    schemas: tuple[SchemaInfo, ...]
    tables: tuple[TableInfo, ...]
    collected_at: datetime
