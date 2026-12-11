"""Recommendation + alert schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    drift_run_id: int | None
    action: str
    secondary_actions: list[str] | None
    severity: str
    confidence: float
    summary: str
    evidence: list[str]
    why_not: list[str] | None
    rule_id: str | None
    created_at: datetime


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    recommendation_id: int | None
    level: str
    message: str
    acknowledged: bool
    channel: str = "internal"
    status: str = "recorded"
    dedupe_key: str | None = None
    attempts: int = 0
    last_error: str | None = None
    payload: dict[str, Any] | None = None
    created_at: datetime
