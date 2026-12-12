"""Challenger schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ChallengerRunRequest(BaseModel):
    window_rows: int = 2000


class ChallengerResultOut(BaseModel):
    type: str
    status: str
    primary_metric: str
    champion_value: float | None
    challenger_value: float | None
    vs_champion_delta: float | None
    margin_required: float | None
    beats_champion: bool
    reason: str | None = None
    snapshot_id: int | None = None


class ChallengerRunOut(BaseModel):
    n_labeled: int
    n_total_rows: int
    window_rows: int
    champion_metrics: dict[str, Any]
    challengers: list[ChallengerResultOut]


class ChallengerSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    challenger_type: str
    rolling_metric: float | None
    vs_champion_delta: float | None
    n_labeled: int
    metrics: dict[str, Any]
    created_at: datetime
