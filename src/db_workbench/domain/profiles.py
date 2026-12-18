"""Domain models and rules for connection profiles."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

ALLOWED_SSLMODES = frozenset(
    {
        "disable",
        "allow",
        "prefer",
        "require",
        "verify-ca",
        "verify-full",
    }
)


class ProfileRole(StrEnum):
    SOURCE = "source"
    TARGET = "target"


class ProfileNotFoundError(LookupError):
    """Raised when a requested connection profile does not exist."""


@dataclass(frozen=True, slots=True)
class ProfileInput:
    """User-provided profile fields. Passwords are never persisted here."""

    display_name: str
    host: str
    port: int
    database: str
    username: str
    role: ProfileRole
    sslmode: str
    password: str | None = None


@dataclass(frozen=True, slots=True)
class ConnectionProfile:
    """Persisted non-secret connection profile."""

    id: str
    display_name: str
    host: str
    port: int
    database: str
    username: str
    role: ProfileRole
    sslmode: str
    created_at: datetime
    updated_at: datetime
    secret_reference: str | None = None

    @property
    def has_saved_secret(self) -> bool:
        return self.secret_reference is not None


def validate_profile_input(value: ProfileInput) -> None:
    """Reject malformed or unsafe profile fields."""

    if not value.display_name.strip() or len(value.display_name) > 200:
        raise ValueError("Display name must be between 1 and 200 characters")

    for field_name, field_value in (
        ("host", value.host),
        ("database", value.database),
        ("username", value.username),
    ):
        if (
            not field_value
            or field_value.strip() != field_value
            or len(field_value) > 255
            or any(ord(character) < 32 for character in field_value)
            or any(character.isspace() for character in field_value)
        ):
            raise ValueError(f"{field_name} must be a valid non-empty identifier")

    if not 1 <= value.port <= 65535:
        raise ValueError("Port must be between 1 and 65535")

    if value.sslmode not in ALLOWED_SSLMODES:
        raise ValueError(f"Unsupported SSL mode: {value.sslmode}")

    if value.password is not None and len(value.password) > 4096:
        raise ValueError("Password is too long")
