"""Create transfer job and per-table progress tables.

Revision ID: 0003_transfer_jobs
Revises: 0002_connection_profiles
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_transfer_jobs"
down_revision: str | None = "0002_connection_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "transfer_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source_profile_id", sa.String(length=36), nullable=False),
        sa.Column("target_profile_id", sa.String(length=36), nullable=False),
        sa.Column("source_label", sa.String(length=255), nullable=False),
        sa.Column("target_label", sa.String(length=255), nullable=False),
        sa.Column("selected_tables", sa.Text(), nullable=False),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("committed_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_conflicts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_transfer_jobs"),
    )
    op.create_table(
        "table_job_progress",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("schema", sa.String(length=255), nullable=False),
        sa.Column("table", sa.String(length=255), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("last_committed_key", sa.Text(), nullable=True),
        sa.Column("rows_read", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_inserted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("conflicts_skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("batches_committed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["transfer_jobs.id"],
            name="fk_table_job_progress_job_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "job_id",
            "schema",
            "table",
            name="pk_table_job_progress",
        ),
    )


def downgrade() -> None:
    op.drop_table("table_job_progress")
    op.drop_table("transfer_jobs")
