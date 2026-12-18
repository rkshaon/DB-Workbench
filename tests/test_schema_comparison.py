from db_workbench.domain.schema_comparison import (
    ColumnSpec,
    DifferenceClassification,
    DifferenceKind,
    IndexSpec,
    PlanOperationKind,
    SchemaSpec,
    TableSpec,
    compare_schemas,
)


def _column(
    name: str = "id",
    *,
    data_type: str = "integer",
    nullable: bool = False,
    default: str | None = None,
    identity: bool = False,
    generated: bool = False,
) -> ColumnSpec:
    return ColumnSpec(
        name=name,
        ordinal_position=1,
        data_type=data_type,
        udt_name="int4",
        formatted_type=data_type,
        is_nullable=nullable,
        default=default,
        is_generated=generated,
        generation_expression="1 + 1" if generated else None,
        is_identity=identity,
        identity_generation="ALWAYS" if identity else None,
    )


def _table(
    name: str = "orders",
    columns: tuple[ColumnSpec, ...] = (_column(),),
    indexes: tuple[IndexSpec, ...] = (),
    unsupported_notes: tuple[str, ...] = (),
) -> TableSpec:
    return TableSpec(
        schema="public",
        name=name,
        kind="table",
        columns=columns,
        constraints=(),
        indexes=indexes,
        unsupported_notes=unsupported_notes,
    )


def _spec(*tables: TableSpec, schemas: tuple[str, ...] = ("public",)) -> SchemaSpec:
    return SchemaSpec(schemas=schemas, tables=tables)


def test_missing_schema_table_and_safe_column_are_planned() -> None:
    source = _spec(
        _table(
            columns=(
                _column("id", nullable=False),
                _column("label", nullable=True),
            )
        ),
        schemas=("public", "reporting"),
    )
    target = _spec(schemas=())

    comparison = compare_schemas(source, target)

    kinds = {difference.kind for difference in comparison.differences}
    assert DifferenceKind.MISSING_SCHEMA in kinds
    assert DifferenceKind.MISSING_TABLE in kinds
    assert {operation.kind for operation in comparison.operations} == {
        PlanOperationKind.CREATE_SCHEMA,
        PlanOperationKind.CREATE_TABLE,
    }


def test_missing_safe_column_is_planned_but_not_null_without_default_is_not() -> None:
    source = _table(
        columns=(
            _column("id", nullable=False),
            _column("optional", nullable=True),
            _column("required", nullable=False),
        )
    )
    target = _table(columns=(_column("id", nullable=False),))

    comparison = compare_schemas(_spec(source), _spec(target))

    safe = {
        difference.object_path: difference
        for difference in comparison.differences
        if difference.kind is DifferenceKind.MISSING_COLUMN
    }
    assert safe["public.orders.optional"].classification is DifferenceClassification.PLAN_SAFE
    assert safe["public.orders.required"].classification is DifferenceClassification.UNSUPPORTED
    assert [
        operation.object_path
        for operation in comparison.operations
        if operation.kind is PlanOperationKind.ADD_COLUMN
    ] == ["public.orders.optional"]


def test_generated_identity_and_volatile_defaults_are_not_planned() -> None:
    source = _table(
        columns=(
            _column("id", nullable=False),
            _column("generated_col", nullable=True, generated=True),
            _column("identity_col", nullable=True, identity=True),
            _column("created_at", nullable=False, default="now()"),
        )
    )
    target = _table(columns=(_column("id", nullable=False),))

    comparison = compare_schemas(_spec(source), _spec(target))
    missing = [
        difference
        for difference in comparison.differences
        if difference.kind is DifferenceKind.MISSING_COLUMN
    ]

    assert all(item.classification is DifferenceClassification.UNSUPPORTED for item in missing)
    assert not comparison.operations


def test_column_mismatches_and_target_only_objects_are_classified() -> None:
    source = _table(columns=(_column("id", data_type="integer"),))
    target = _table(
        columns=(
            _column("id", data_type="bigint"),
            _column("target_only", nullable=True),
        )
    )

    comparison = compare_schemas(_spec(source), _spec(target))
    by_kind = {difference.kind: difference for difference in comparison.differences}

    assert by_kind[DifferenceKind.COLUMN_TYPE_MISMATCH].classification is (
        DifferenceClassification.UNSUPPORTED
    )
    assert by_kind[DifferenceKind.EXTRA_COLUMN].classification is (
        DifferenceClassification.TARGET_ONLY
    )


def test_index_policy_is_conservative() -> None:
    source = _table(
        columns=(_column("id", nullable=False),),
        indexes=(
            IndexSpec("orders_btree", False, False, "btree", "CREATE INDEX ..."),
            IndexSpec("orders_unique", True, False, "btree", "CREATE UNIQUE INDEX ..."),
            IndexSpec("orders_brin", False, False, "brin", "CREATE INDEX ..."),
            IndexSpec("orders_gin", False, False, "gin", "CREATE INDEX ..."),
        ),
    )
    target = _table(columns=(_column("id", nullable=False),))

    comparison = compare_schemas(_spec(source), _spec(target))
    missing = {
        difference.object_path: difference
        for difference in comparison.differences
        if difference.kind is DifferenceKind.MISSING_INDEX
    }

    assert (
        missing["public.orders.orders_btree"].classification is DifferenceClassification.PLAN_SAFE
    )
    assert missing["public.orders.orders_unique"].classification is (
        DifferenceClassification.UNSUPPORTED
    )
    assert missing["public.orders.orders_brin"].classification is DifferenceClassification.PLAN_SAFE
    assert missing["public.orders.orders_gin"].classification is DifferenceClassification.PLAN_SAFE


def test_fingerprint_is_deterministic_and_changes_with_metadata() -> None:
    source = _spec(_table())
    target = _spec(_table())
    first = compare_schemas(source, target).fingerprint
    second = compare_schemas(source, target).fingerprint
    changed = compare_schemas(
        source,
        _spec(_table(columns=(_column("id", nullable=False), _column("extra", nullable=True)))),
    ).fingerprint

    assert first == second
    assert first != changed


def test_unsupported_notes_become_unsupported_differences() -> None:
    source = _spec(_table(unsupported_notes=("Foreign table metadata may be incomplete.",)))
    target = _spec(_table())

    comparison = compare_schemas(source, target)

    assert any(
        difference.kind is DifferenceKind.UNSUPPORTED_FEATURE and "Foreign table" in difference.note
        for difference in comparison.unsupported_differences
    )
