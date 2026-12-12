"""Performance-monitoring schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class LabelSubmissionOut(BaseModel):
    matched: int
    unmatched: int
    batches: list[int]
    snapshots_created: int


class PerformanceSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    batch_id: int | None
    metrics: dict[str, Any]
    n_labeled: int
    label_coverage: float
    created_at: datetime


class MetricDeltaOut(BaseModel):
    baseline: float | None
    current: float | None
    delta: float | None
    ci_low: float | None
    ci_high: float | None


class ComparisonOut(BaseModel):
    status: str
    reason: str | None = None
    task_type: str
    primary_metric: str
    baseline: dict[str, Any]
    current: dict[str, Any]
    deltas: dict[str, MetricDeltaOut] = {}
