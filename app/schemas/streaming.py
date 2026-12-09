"""Streaming/simulator schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StreamStartRequest(BaseModel):
    scenario: str = "sudden_covariate"
    seed: int = 42
    n_rows: int = Field(default=2000, ge=100, le=200_000)
    rows_per_second: float | None = None
    delta: float = 0.002


class SimulateRequest(BaseModel):
    scenario: str = "sudden_covariate"
    seed: int = 42
    n_rows: int = Field(default=2000, ge=100, le=200_000)
    delta: float = 0.002


class StreamEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    feature: str
    detector: str
    index_in_stream: int
    timestamp: datetime | None
    detected_at_value: float | None
    params: dict[str, Any] | None


class StreamStatusOut(BaseModel):
    status: str
    index: int = 0
    n_rows: int = 0
    n_events: int = 0
    dropped_events: int = 0
    injections: list[dict[str, Any]] = []
