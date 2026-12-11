"""Recommendation + alert endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.helpers import get_project_or_404
from app.config import Settings
from app.db.models import Alert, DriftRun, Recommendation
from app.deps import get_app_settings, get_db, require_api_key
from app.schemas.recommendations import AlertOut, RecommendationOut
from app.services.recommend.engine import evaluate_and_persist

router = APIRouter(prefix="/projects/{project_id}", tags=["recommendations"])


@router.get("/recommendation/latest", response_model=RecommendationOut | None)
def latest_recommendation(
    project_id: int, db: Annotated[Session, Depends(get_db)]
) -> Recommendation | None:
    get_project_or_404(db, project_id)
    return (
        db.query(Recommendation)
        .filter_by(project_id=project_id)
        .order_by(Recommendation.id.desc())
        .first()
    )


@router.get("/recommendation", response_model=list[RecommendationOut])
def recommendation_history(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Recommendation]:
    get_project_or_404(db, project_id)
    return (
        db.query(Recommendation)
        .filter_by(project_id=project_id)
        .order_by(Recommendation.id.desc())
        .limit(limit)
        .all()
    )


@router.post(
    "/recommendation/evaluate",
    response_model=RecommendationOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def evaluate_latest(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Recommendation:
    project = get_project_or_404(db, project_id)
    run = db.query(DriftRun).filter_by(project_id=project_id).order_by(DriftRun.id.desc()).first()
    if run is None:
        raise HTTPException(status_code=404, detail="No drift runs to evaluate yet.")
    return evaluate_and_persist(db, project, run, settings=settings)


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Alert]:
    get_project_or_404(db, project_id)
    return (
        db.query(Alert)
        .filter_by(project_id=project_id)
        .order_by(Alert.id.desc())
        .limit(limit)
        .all()
    )


@router.post(
    "/alerts/{alert_id}/acknowledge",
    response_model=AlertOut,
    dependencies=[Depends(require_api_key)],
)
def acknowledge_alert(
    project_id: int, alert_id: int, db: Annotated[Session, Depends(get_db)]
) -> Alert:
    get_project_or_404(db, project_id)
    alert = db.get(Alert, alert_id)
    if alert is None or alert.project_id != project_id:
        raise HTTPException(status_code=404, detail="Alert not found for this project.")
    alert.acknowledged = True
    db.commit()
    db.refresh(alert)
    return alert
