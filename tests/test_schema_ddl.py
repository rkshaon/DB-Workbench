from datetime import UTC, datetime

import pytest

from db_workbench.domain.schema_apply import UnsupportedPlanError
from db_workbench.domain.schema_comparison import (
    ColumnSpec,
    ConstraintSpec,
    IndexSpec,
    PlanOperation,
    PlanOperationKind,
    SchemaComparison,
    SchemaSpec,
    TableSpec,
    compare_schemas,
)
from db_workbench.infrastructure.schema_ddl import build_plan_ddl, quote_identifier


def _column(
    name: str = "id",
    *,
    data_type: str = "integer",
    formatted_type: str = "integer",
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
        formatted_type=formatted_type,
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
    constraints: tuple[ConstraintSpec, ...] = (),
    indexes: tuple[IndexSpec, ...] = (),
) -> TableSpec:
    return TableSpec(
        schema="public",
        name=name,
        kind="table",
        columns=columns,
        constraints=constraints,
        indexes=indexes,
    )


def _spec(*tables: TableSpec, schemas: tuple[str, ...] = ("public",)) -> SchemaSpec:
    return SchemaSpec(schemas=schemas, tables=tables)


def test_build_plan_ddl_creates_schema_table_and_index() -> None:
    source = _spec(
        _table(
            constraints=(ConstraintSpec("orders_pkey", "primary key", "PRIMARY KEY (id)"),),
            indexes=(
                IndexSpec(
                    "orders_label_idx",
                    False,
                    False,
                    "btree",
                    "CREATE INDEX orders_label_idx ON public.orders USING btree (label)",
                ),
            ),
        ),
        schemas=("public", "reporting"),
    )
    target = _spec(schemas=())
    comparison = compare_schemas(source, target)

    statements = build_plan_ddl(comparison, source, target)
    sql = [statement.sql for statement in statements]

    assert any(statement.startswith('CREATE SCHEMA "reporting"') for statement in sql)
    assert any(statement.startswith('CREATE TABLE "public"."orders"') for statement in sql)
    assert any('"id" integer NOT NULL' in statement for statement in sql)
    assert any('CONSTRAINT "orders_pkey" PRIMARY KEY (id)' in statement for statement in sql)
    assert any(statement.startswith("CREATE INDEX orders_label_idx") for statement in sql)


def test_build_plan_ddl_adds_safe_column() -> None:
    source = _table(columns=(_column(), _column("label", nullable=True)))
    target = _table()
    comparison = compare_schemas(_spec(source), _spec(target))

    statements = build_plan_ddl(comparison, _spec(source), _spec(target))

    assert statements[0].sql.startswith('ALTER TABLE "public"."orders" ADD COLUMN "label"')
    assert "integer" in statements[0].sql


def test_build_plan_ddl_creates_supported_index() -> None:
    source = _table(
        columns=(_column(),),
        indexes=(
            IndexSpec(
                "orders_label_idx",
                False,
                False,
                "btree",
                "CREATE INDEX orders_label_idx ON public.orders USING btree (label)",
            ),
        ),
    )
    target = _table()
    comparison = compare_schemas(_spec(source), _spec(target))

    statements = build_plan_ddl(comparison, _spec(source), _spec(target))

    assert statements[0].sql == "CREATE INDEX orders_label_idx ON public.orders USING btree (label)"


def test_build_plan_ddl_rejects_generated_columns_and_user_defined_types() -> None:
    generated_source = _spec(_table(columns=(_column("id", generated=True),)))
    generated_target = _spec()
    generated_comparison = _manual_table_operation("public.orders")

    with pytest.raises(UnsupportedPlanError):
        build_plan_ddl(generated_comparison, generated_source, generated_target)

    typed_source = _spec(
        _table(
            columns=(
                _column("payload", data_type="USER-DEFINED", formatted_type="public.custom_type"),
            )
        )
    )
    typed_target = _spec()
    typed_comparison = _manual_table_operation("public.orders")

    with pytest.raises(UnsupportedPlanError):
        build_plan_ddl(typed_comparison, typed_source, typed_target)


def test_build_plan_ddl_rejects_unsafe_constraints_and_defaults() -> None:
    constraint_source = _spec(
        _table(
            columns=(_column(),),
            constraints=(
                ConstraintSpec("orders_fk", "foreign key", "FOREIGN KEY (id) REFERENCES other(id)"),
            ),
        )
    )
    constraint_target = _spec()
    constraint_comparison = _manual_table_operation("public.orders")

    with pytest.raises(UnsupportedPlanError):
        build_plan_ddl(constraint_comparison, constraint_source, constraint_target)

    volatile_source = _spec(
        _table(columns=(_column(), _column("created_at", nullable=False, default="now()")))
    )
    volatile_target = _spec()
    volatile_comparison = _manual_table_operation("public.orders")

    with pytest.raises(UnsupportedPlanError):
        build_plan_ddl(volatile_comparison, volatile_source, volatile_target)


def _manual_table_operation(object_path: str) -> SchemaComparison:
    return SchemaComparison(
        source_label="source",
        target_label="target",
        differences=(),
        operations=(
            PlanOperation(
                kind=PlanOperationKind.CREATE_TABLE,
                object_path=object_path,
                description="manual test operation",
            ),
        ),
        fingerprint="test",
        generated_at=datetime.now(UTC),
    )


def test_quote_identifier_escapes_quotes() -> None:
    assert quote_identifier('we"ird') == '"we""ird"'
    with pytest.raises(UnsupportedPlanError):
        quote_identifier("bad\x00name")
