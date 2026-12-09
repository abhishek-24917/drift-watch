"""Report schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ReportCreateRequest(BaseModel):
    drift_run_id: int | None = None


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    drift_run_id: int | None
    kind: str
    format: str
    created_at: datetime
