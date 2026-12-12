"""SQLAlchemy 2.0 declarative models.

Phase 0: ``projects``. Phase 2 adds model versions, reference datasets,
batches, predictions, drift runs and per-feature results.
Later-phase tables (stream_events, performance_snapshots, challengers,
recommendations, reports, alerts) arrive with their phases (ADR-003).

Large raw data lives as Parquet on the storage volume; Postgres holds
metadata + JSONB stats/config only.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB, "postgresql")


class Base(DeclarativeBase):
    """Declarative base for all ModelDriftWatch tables."""


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "task_type IN ('regression', 'binary', 'multiclass')",
            name="ck_projects_task_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False, default="regression")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProjectWebhookConfig(Base):
    """Per-project webhook override (migration 0009); falls back to global env webhook."""

    __tablename__ = "project_webhook_configs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    signing_secret: Mapped[str | None] = mapped_column(String(512), nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("project_id", "name", "version", name="uq_model_version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="1")
    # Nullable for model-less mode (the default): data carries its own predictions.
    artifact_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    framework: Mapped[str | None] = mapped_column(String(64), nullable=True)
    feature_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    feature_importance: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReferenceDataset(Base):
    __tablename__ = "reference_datasets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    stats_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    isolation_forest_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    anomaly_score_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (Index("ix_batches_project_received", "project_id", "received_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="upload")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Queued analysis lifecycle (migration 0010): pending|processing|completed|failed.
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="completed", server_default="completed"
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_dataset_id: Mapped[int | None] = mapped_column(
        ForeignKey("reference_datasets.id", ondelete="SET NULL"), nullable=True
    )


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (UniqueConstraint("batch_id", "row_key", name="uq_prediction_batch_row_key"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_key: Mapped[str] = mapped_column(String(255), nullable=False)
    prediction_float: Mapped[float | None] = mapped_column(Float, nullable=True)
    prediction_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    prediction_proba: Mapped[float | None] = mapped_column(Float, nullable=True)
    label_float: Mapped[float | None] = mapped_column(Float, nullable=True)
    label_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    label_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DriftRun(Base):
    __tablename__ = "drift_runs"
    __table_args__ = (Index("ix_drift_runs_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reference_dataset_id: Mapped[int | None] = mapped_column(
        ForeignKey("reference_datasets.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    dataset_drift: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    drifted_feature_share: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    low_confidence: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    prediction_drift: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    multivariate_anomaly_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    multivariate_details: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    quality_findings: Mapped[list[Any] | None] = mapped_column(JSONType, nullable=True)

    feature_results: Mapped[list["FeatureDriftResult"]] = relationship(
        back_populates="drift_run",
        cascade="all, delete-orphan",
        order_by="FeatureDriftResult.feature",
    )


class StreamEvent(Base):
    __tablename__ = "stream_events"
    __table_args__ = (Index("ix_stream_events_project_index", "project_id", "index_in_stream"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=True
    )
    feature: Mapped[str] = mapped_column(String(255), nullable=False)
    detector: Mapped[str] = mapped_column(String(64), nullable=False)
    index_in_stream: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detected_at_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (Index("ix_recommendations_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    drift_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("drift_runs.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    secondary_actions: Mapped[list[Any] | None] = mapped_column(JSONType, nullable=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    why_not: Mapped[list[Any] | None] = mapped_column(JSONType, nullable=True)
    rule_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recommendation_id: Mapped[int | None] = mapped_column(
        ForeignKey("recommendations.id", ondelete="SET NULL"), nullable=True
    )
    level: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Webhook delivery events (migration 0008): internal alerts keep defaults.
    channel: Mapped[str] = mapped_column(
        String(32), nullable=False, default="internal", server_default="internal"
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="recorded", server_default="recorded"
    )
    dedupe_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (Index("ix_reports_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    drift_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("drift_runs.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="on_demand")
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChallengerSnapshot(Base):
    __tablename__ = "challenger_snapshots"
    __table_args__ = (Index("ix_challenger_snapshots_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    challenger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    rolling_metric: Mapped[float | None] = mapped_column(Float, nullable=True)
    vs_champion_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    n_labeled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PerformanceSnapshot(Base):
    __tablename__ = "performance_snapshots"
    __table_args__ = (Index("ix_perf_snapshots_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=True
    )
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    n_labeled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    label_coverage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FeatureDriftResult(Base):
    __tablename__ = "feature_drift_results"
    __table_args__ = (Index("ix_feature_drift_run_feature", "drift_run_id", "feature"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    drift_run_id: Mapped[int] = mapped_column(
        ForeignKey("drift_runs.id", ondelete="CASCADE"), nullable=False
    )
    feature: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    test: Mapped[str] = mapped_column(String(32), nullable=False)
    statistic: Mapped[float] = mapped_column(Float, nullable=False)
    p_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_value_adjusted: Mapped[float | None] = mapped_column(Float, nullable=True)
    psi: Mapped[float | None] = mapped_column(Float, nullable=True)
    effect_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    drifted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    importance_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unseen_category_rate: Mapped[float | None] = mapped_column(Float, nullable=True)

    drift_run: Mapped["DriftRun"] = relationship(back_populates="feature_results")
