"""Shared router helpers: 404 handling, form-JSON parsing, schema resolution."""

import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from modeldriftwatch.app.db.models import Project
from modeldriftwatch.app.services.ingestion import IngestionError, validate_schema


def get_project_or_404(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def parse_schema_json(raw: str | None) -> dict[str, str] | None:
    if raw is None or raw == "":
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=422, detail=f"feature_schema is not valid JSON: {exc}"
        ) from exc
    if not isinstance(parsed, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
    ):
        raise HTTPException(
            status_code=422, detail="feature_schema must be a JSON object of string roles."
        )
    try:
        return validate_schema(parsed)
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
