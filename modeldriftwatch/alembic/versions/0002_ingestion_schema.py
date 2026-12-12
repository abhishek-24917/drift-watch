"""Phase 2 ingestion schema: model_versions, reference_datasets, batches,
predictions, drift_runs, feature_drift_results.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("version", sa.String(64), nullable=False, server_default="1"),
        sa.Column("artifact_path", sa.String(1024), nullable=True),
        sa.Column("framework", sa.String(64), nullable=True),
        sa.Column("feature_schema", JSONB, nullable=True),
        sa.Column("feature_importance", JSONB, nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", "version", name="uq_model_version"),
    )
    op.create_index("ix_model_versions_project_id", "model_versions", ["project_id"])

    op.create_table(
        "reference_datasets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=True),
        sa.Column("storage_path", sa.String(1024), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("stats_json", JSONB, nullable=False, server_default="{}"),
        sa.Column("isolation_forest_path", sa.String(1024), nullable=True),
        sa.Column("anomaly_score_threshold", sa.Float(), nullable=True),
        _ts("created_at"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_version_id"], ["model_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reference_datasets_project_id", "reference_datasets", ["project_id"])
    op.create_index("ix_reference_datasets_content_hash", "reference_datasets", ["content_hash"])

    op.create_table(
        "batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("model_version_id", sa.Integer(), nullable=True),
        _ts("received_at"),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False, server_default="upload"),
        sa.Column("storage_path", sa.String(1024), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_version_id"], ["model_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_batches_project_received", "batches", ["project_id", "received_at"])
    op.create_index("ix_batches_content_hash", "batches", ["content_hash"])

    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("row_key", sa.String(255), nullable=False),
        sa.Column("prediction_float", sa.Float(), nullable=True),
        sa.Column("prediction_label", sa.String(255), nullable=True),
        sa.Column("prediction_proba", sa.Float(), nullable=True),
        sa.Column("label_float", sa.Float(), nullable=True),
        sa.Column("label_label", sa.String(255), nullable=True),
        sa.Column("label_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", "row_key", name="uq_prediction_batch_row_key"),
    )
    op.create_index("ix_predictions_batch_id", "predictions", ["batch_id"])

    op.create_table(
        "drift_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("reference_dataset_id", sa.Integer(), nullable=True),
        _ts("created_at"),
        sa.Column("config_snapshot", JSONB, nullable=False, server_default="{}"),
        sa.Column("dataset_drift", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("drifted_feature_share", sa.Float(), server_default="0", nullable=False),
        sa.Column("low_confidence", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("prediction_drift", JSONB, nullable=True),
        sa.Column("multivariate_anomaly_rate", sa.Float(), nullable=True),
        sa.Column("multivariate_details", JSONB, nullable=True),
        sa.Column("quality_findings", JSONB, nullable=True),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["reference_dataset_id"], ["reference_datasets.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id"),
    )
    op.create_index("ix_drift_runs_project_created", "drift_runs", ["project_id", "created_at"])

    op.create_table(
        "feature_drift_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("drift_run_id", sa.Integer(), nullable=False),
        sa.Column("feature", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=True),
        sa.Column("test", sa.String(32), nullable=False),
        sa.Column("statistic", sa.Float(), nullable=False),
        sa.Column("p_value", sa.Float(), nullable=True),
        sa.Column("p_value_adjusted", sa.Float(), nullable=True),
        sa.Column("psi", sa.Float(), nullable=True),
        sa.Column("effect_size", sa.Float(), nullable=True),
        sa.Column("drifted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False, server_default="none"),
        sa.Column("importance_weight", sa.Float(), server_default="0", nullable=False),
        sa.Column("unseen_category_rate", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["drift_run_id"], ["drift_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_feature_drift_run_feature", "feature_drift_results", ["drift_run_id", "feature"]
    )


def downgrade() -> None:
    op.drop_table("feature_drift_results")
    op.drop_table("drift_runs")
    op.drop_table("predictions")
    op.drop_table("batches")
    op.drop_table("reference_datasets")
    op.drop_table("model_versions")
