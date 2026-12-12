"""Alert webhook delivery columns.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "alerts", sa.Column("channel", sa.String(32), server_default="internal", nullable=False)
    )
    op.add_column(
        "alerts", sa.Column("status", sa.String(32), server_default="recorded", nullable=False)
    )
    op.add_column("alerts", sa.Column("dedupe_key", sa.String(255), nullable=True))
    op.add_column("alerts", sa.Column("attempts", sa.Integer(), server_default="0", nullable=False))
    op.add_column("alerts", sa.Column("last_error", sa.Text(), nullable=True))
    op.add_column("alerts", sa.Column("payload", JSONB, nullable=True))
    op.create_index("ix_alerts_dedupe_key", "alerts", ["dedupe_key"])


def downgrade() -> None:
    op.drop_index("ix_alerts_dedupe_key", table_name="alerts")
    for column in ("payload", "last_error", "attempts", "dedupe_key", "status", "channel"):
        op.drop_column("alerts", column)
