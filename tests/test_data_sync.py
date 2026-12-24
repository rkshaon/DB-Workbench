import pytest

from db_workbench.domain.data_sync import (
    SyncValidationError,
    TableTransferSpec,
    order_tables,
    validate_batch_size,
)


def _spec(name: str, dependencies: tuple[tuple[str, str], ...] = ()) -> TableTransferSpec:
    return TableTransferSpec(
        schema="public",
        name=name,
        columns=("id",),
        key_columns=("id",),
        dependencies=dependencies,
        warnings=(),
    )


def test_order_tables_respects_dependencies() -> None:
    child = _spec("orders", (("public", "customers"),))
    parent = _spec("customers")

    ordered = order_tables((child, parent))

    assert [spec.name for spec in ordered] == ["customers", "orders"]


def test_order_tables_rejects_dependency_cycles() -> None:
    first = _spec("a", (("public", "b"),))
    second = _spec("b", (("public", "a"),))

    with pytest.raises(SyncValidationError):
        order_tables((first, second))


def test_validate_batch_size_bounds() -> None:
    assert validate_batch_size(500) == 500
    with pytest.raises(SyncValidationError):
        validate_batch_size(0)
    with pytest.raises(SyncValidationError):
        validate_batch_size(10_001)
