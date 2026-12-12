"""Recommendation + alert endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.helpers import get_project_or_404
from app.config import Settings
from app.db.models import Alert, DriftRun, ProjectWebhookConfig, Recommendation
from app.deps import get_app_settings, get_db, require_api_key
from app.schemas.recommendations import (
    AlertOut,
    RecommendationOut,
    WebhookConfigIn,
    WebhookConfigOut,
)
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


def _webhook_out(config: ProjectWebhookConfig) -> WebhookConfigOut:
    secret = config.signing_secret
    preview = (
        ("••••" + secret[-4:]) if secret and len(secret) >= 4 else ("••••" if secret else None)
    )
    return WebhookConfigOut(
        project_id=config.project_id,
        url=config.url,
        enabled=config.enabled,
        has_signing_secret=bool(secret),
        signing_secret_preview=preview,
        updated_at=config.updated_at,
    )


@router.get("/webhook-config", response_model=WebhookConfigOut | None)
def get_webhook_config(
    project_id: int, db: Annotated[Session, Depends(get_db)]
) -> WebhookConfigOut | None:
    get_project_or_404(db, project_id)
    config = db.query(ProjectWebhookConfig).filter_by(project_id=project_id).first()
    return _webhook_out(config) if config is not None else None


@router.put(
    "/webhook-config",
    response_model=WebhookConfigOut,
    dependencies=[Depends(require_api_key)],
)
def put_webhook_config(
    project_id: int,
    payload: WebhookConfigIn,
    db: Annotated[Session, Depends(get_db)],
) -> WebhookConfigOut:
    get_project_or_404(db, project_id)
    config = db.query(ProjectWebhookConfig).filter_by(project_id=project_id).first()
    if config is None:
        config = ProjectWebhookConfig(
            project_id=project_id,
            url=payload.url,
            signing_secret=payload.signing_secret,
            enabled=payload.enabled,
        )
        db.add(config)
    else:
        config.url = payload.url
        config.signing_secret = payload.signing_secret
        config.enabled = payload.enabled
    db.commit()
    db.refresh(config)
    return _webhook_out(config)


@router.delete("/webhook-config", status_code=204, dependencies=[Depends(require_api_key)])
def delete_webhook_config(project_id: int, db: Annotated[Session, Depends(get_db)]) -> None:
    get_project_or_404(db, project_id)
    config = db.query(ProjectWebhookConfig).filter_by(project_id=project_id).first()
    if config is None:
        raise HTTPException(status_code=404, detail="No webhook config for this project.")
    db.delete(config)
    db.commit()
    return None
