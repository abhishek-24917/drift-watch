"""Model/reference/batch/drift response schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    version: str
    artifact_path: str | None
    framework: str | None
    feature_schema: dict[str, Any] | None
    feature_importance: dict[str, Any] | None
    is_active: bool


class ReferenceDatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    model_version_id: int | None
    row_count: int
    content_hash: str
    anomaly_score_threshold: float | None
    has_isolation_forest: bool = False


class RebaselineRequest(BaseModel):
    batch_id: int


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    model_version_id: int | None
    row_count: int
    source: str
    status: str = "completed"
    error_message: str | None = None
    received_at: datetime


class FeatureDriftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    feature: str
    role: str | None
    test: str
    statistic: float
    p_value: float | None
    p_value_adjusted: float | None
    psi: float | None
    effect_size: float | None
    drifted: bool
    severity: str
    importance_weight: float
    unseen_category_rate: float | None


class DriftRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_id: int
    project_id: int
    created_at: datetime
    dataset_drift: bool
    drifted_feature_share: float
    low_confidence: bool
    multivariate_anomaly_rate: float | None
    prediction_drift: dict[str, Any] | None
    quality_findings: list[Any] | None
    features: list[FeatureDriftOut] = []


class BatchUploadOut(BaseModel):
    batch_id: int
    drift_run_id: int | None
    row_count: int
    dataset_drift: bool = False
    drifted_feature_share: float = 0.0
    low_confidence: bool = False
    multivariate_anomaly_rate: float | None = None
    status: str = "completed"
