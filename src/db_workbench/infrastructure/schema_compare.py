"""Read-only schema comparison workflow."""

from __future__ import annotations

from ..domain.profiles import ConnectionProfile
from ..domain.schema_comparison import (
    SchemaComparison,
    compare_schemas,
    schema_spec_from_snapshot,
)
from .metadata import load_metadata


def compare_profiles(
    source: ConnectionProfile,
    source_password: str | None,
    target: ConnectionProfile,
    target_password: str | None,
) -> SchemaComparison:
    """Compare source and target schemas without modifying either database."""

    source_snapshot = load_metadata(source, source_password)
    target_snapshot = load_metadata(target, target_password)

    return compare_schemas(
        source=schema_spec_from_snapshot(source_snapshot),
        target=schema_spec_from_snapshot(target_snapshot),
        source_label=f"{source.display_name} [{source.role.value}]",
        target_label=f"{target.display_name} [{target.role.value}]",
    )
