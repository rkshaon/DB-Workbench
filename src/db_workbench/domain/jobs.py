"""Persistent transfer-job models and cursor serialization."""

from __future__ import annotations

import base64
import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from .data_sync import TableSyncState


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_FAILED = "partially_failed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class JobNotFoundError(LookupError):
    """Raised when a transfer job does not exist."""


class JobStateError(RuntimeError):
    """Raised when a job cannot transition to the requested state."""


@dataclass(frozen=True, slots=True)
class TransferJob:
    id: str
    source_profile_id: str
    target_profile_id: str
    source_label: str
    target_label: str
    selected_tables: tuple[tuple[str, str], ...]
    batch_size: int
    status: JobState
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    committed_rows: int
    skipped_conflicts: int

    @property
    def can_resume(self) -> bool:
        return self.status in {
            JobState.PARTIALLY_FAILED,
            JobState.FAILED,
            JobState.CANCELLED,
            JobState.INTERRUPTED,
        }


@dataclass(frozen=True, slots=True)
class TableJobProgress:
    job_id: str
    schema: str
    name: str
    state: TableSyncState
    last_committed_key: tuple[object, ...] | None
    rows_read: int
    rows_inserted: int
    conflicts_skipped: int
    batches_committed: int
    error: str | None
    updated_at: datetime

    @property
    def object_path(self) -> str:
        return f"{self.schema}.{self.name}"


def new_job_id() -> str:
    return uuid.uuid4().hex


def serialize_key(key: tuple[object, ...] | None) -> str | None:
    """Serialize a committed key cursor without storing row payloads."""

    if key is None:
        return None
    return json.dumps([_encode_key_part(part) for part in key], separators=(",", ":"))


def deserialize_key(value: str | None) -> tuple[object, ...] | None:
    if value is None:
        return None
    parts = json.loads(value)
    if not isinstance(parts, list):
        raise ValueError("Invalid key cursor")
    return tuple(_decode_key_part(part) for part in parts)


def _encode_key_part(value: object) -> dict[str, object]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int):
        return {"type": "int", "value": value}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, str):
        return {"type": "str", "value": value}
    if isinstance(value, Decimal):
        return {"type": "decimal", "value": str(value)}
    if isinstance(value, datetime):
        return {"type": "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {"type": "date", "value": value.isoformat()}
    if isinstance(value, time):
        return {"type": "time", "value": value.isoformat()}
    if isinstance(value, UUID):
        return {"type": "uuid", "value": str(value)}
    if isinstance(value, bytes | bytearray):
        return {"type": "bytes", "value": base64.b64encode(bytes(value)).decode("ascii")}
    raise TypeError(f"Unsupported key type: {type(value).__name__}")


def _decode_key_part(value: object) -> object:
    if not isinstance(value, dict):
        raise ValueError("Invalid key cursor part")
    kind = value.get("type")
    payload = value.get("value")

    if kind == "null":
        return None
    if kind == "bool":
        return bool(payload)
    if kind == "int":
        return int(str(payload))
    if kind == "float":
        return float(str(payload))
    if kind == "str":
        return str(payload)
    if kind == "decimal":
        return Decimal(str(payload))
    if kind == "datetime":
        return datetime.fromisoformat(str(payload))
    if kind == "date":
        return date.fromisoformat(str(payload))
    if kind == "time":
        return time.fromisoformat(str(payload))
    if kind == "uuid":
        return UUID(str(payload))
    if kind == "bytes":
        return base64.b64decode(str(payload))
    raise ValueError(f"Unsupported key type: {kind}")
