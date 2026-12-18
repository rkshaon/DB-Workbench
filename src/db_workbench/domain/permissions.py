"""Permission diagnostics for read-only PostgreSQL connections."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PermissionDiagnostics:
    """Least-privilege summary for a connected PostgreSQL role."""

    role: str
    is_superuser: bool
    can_create_databases: bool
    can_create_roles: bool
    is_replication: bool
    can_bypass_rls: bool
    can_connect: bool
    can_create_schema: bool

    @property
    def warnings(self) -> tuple[str, ...]:
        warnings: list[str] = []
        if self.is_superuser:
            warnings.append("Role has SUPERUSER privileges.")
        if self.can_create_databases:
            warnings.append("Role can create databases.")
        if self.can_create_roles:
            warnings.append("Role can create roles.")
        if self.is_replication:
            warnings.append("Role has REPLICATION privileges.")
        if self.can_bypass_rls:
            warnings.append("Role can bypass row-level security.")
        return tuple(warnings)
