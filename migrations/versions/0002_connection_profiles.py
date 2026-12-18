"""Create connection profile and secret reference tables.

Revision ID: 0002_connection_profiles
Revises: 0001_app_settings
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_connection_profiles"
down_revision: str | None = "0001_app_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "connection_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("database", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("sslmode", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("port >= 1 AND port <= 65535", name="ck_connection_profiles_port"),
        sa.CheckConstraint(
            "role IN ('source', 'target')",
            name="ck_connection_profiles_role",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_connection_profiles"),
    )
    op.create_table(
        "secret_references",
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("reference", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["connection_profiles.id"],
            name="fk_secret_references_profile_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("profile_id", name="pk_secret_references"),
        sa.UniqueConstraint("reference", name="uq_secret_references_reference"),
    )


def downgrade() -> None:
    op.drop_table("secret_references")
    op.drop_table("connection_profiles")
