"""Drop per-project webhook signing secrets (env-only by design).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("project_webhook_configs", "signing_secret")


def downgrade() -> None:
    import sqlalchemy as sa

    op.add_column(
        "project_webhook_configs", sa.Column("signing_secret", sa.String(512), nullable=True)
    )
