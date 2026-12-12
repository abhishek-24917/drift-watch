"""Batch analysis status + reference provenance.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "batches",
        sa.Column("status", sa.String(32), server_default="completed", nullable=False),
    )
    op.add_column("batches", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column("batches", sa.Column("reference_dataset_id", sa.Integer(), nullable=True))
    # Batch mode: ADD CONSTRAINT is unsupported on SQLite outside batch recreate.
    with op.batch_alter_table("batches") as batch_op:
        batch_op.create_foreign_key(
            "fk_batches_reference_dataset_id",
            "reference_datasets",
            ["reference_dataset_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("batches") as batch_op:
        batch_op.drop_constraint("fk_batches_reference_dataset_id", type_="foreignkey")
    op.drop_column("batches", "reference_dataset_id")
    op.drop_column("batches", "error_message")
    op.drop_column("batches", "status")
