"""Champion vs challengers: run evaluation, history, explicit promote.

Challengers never replace the champion automatically. ``promote`` is an
explicit user action that registers the challenger's persisted artifact as a
new active model version (schema/importance copied from the current champion).
"""

import uuid
from pathlib import Path
from typing import Annotated, Any

import joblib
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from modeldriftwatch.app.api.helpers import get_project_or_404
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import ChallengerSnapshot, ModelVersion
from modeldriftwatch.app.db.repositories import active_model_version
from modeldriftwatch.app.deps import get_app_settings, get_db, require_api_key
from modeldriftwatch.app.schemas.incremental import (
    ChallengerResultOut,
    ChallengerRunOut,
    ChallengerRunRequest,
    ChallengerSnapshotOut,
)
from modeldriftwatch.app.schemas.ingestion import ModelVersionOut
from modeldriftwatch.app.services.incremental.dataset import collect_labeled_dataset
from modeldriftwatch.app.services.incremental.evaluate import ChallengerConfig, evaluate_challenger
from modeldriftwatch.app.services.incremental.lgbm_challenger import train_window_challenger
from modeldriftwatch.app.services.incremental.river_challenger import RiverChallenger
from modeldriftwatch.app.services.ingestion import features_of_role
from modeldriftwatch.app.services.performance.metrics import PRIMARY_METRIC, compute_metrics

router = APIRouter(prefix="/projects/{project_id}/challengers", tags=["challengers"])


def _persist_model(settings: Settings, project_id: int, kind: str, model: Any) -> str:
    dest = (
        settings.storage_dir
        / "projects"
        / str(project_id)
        / "challengers"
        / f"{kind}_{uuid.uuid4().hex}.joblib"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, dest)
    return str(dest)


@router.post(
    "/run",
    response_model=ChallengerRunOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def run_challengers(
    project_id: int,
    payload: ChallengerRunRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ChallengerRunOut:
    project = get_project_or_404(db, project_id)
    task_type = project.task_type
    dataset = collect_labeled_dataset(db, project_id)
    config = ChallengerConfig(window_rows=payload.window_rows)
    window = int(payload.window_rows)
    frame = dataset.features.tail(window).reset_index(drop=True)
    y_window = dataset.y.tail(window).reset_index(drop=True)
    champ_window = dataset.champion_pred.tail(window).reset_index(drop=True)
    n_labeled = int(len(frame))
    primary = PRIMARY_METRIC.get(task_type, "rmse")
    champion_metrics = (
        compute_metrics(y_window, champ_window, task_type=task_type) if n_labeled else {}
    )

    results: list[ChallengerResultOut] = []

    # --- River prequential challenger -------------------------------------
    river = RiverChallenger(task_type, list(frame.columns))
    if n_labeled:
        river.fit_frame(frame, y_window)
    river_metrics = river.rolling_metrics()
    recent_idx = [t[0] for t in river.recent]
    if recent_idx:
        champ_recent = compute_metrics(
            y_window.iloc[recent_idx], champ_window.iloc[recent_idx], task_type=task_type
        )
    else:
        champ_recent = champion_metrics
    river_eval = evaluate_challenger(
        "river",
        champ_recent,
        river_metrics,
        n_labeled,
        task_type,
        config,
        extra={"evaluation_window": "river rolling window (prequential)"},
    )
    river_artifact = (
        _persist_model(settings, project_id, "river", river.model) if n_labeled else None
    )
    river_snap = ChallengerSnapshot(
        project_id=project_id,
        challenger_type="river",
        rolling_metric=river_metrics.get(primary),
        vs_champion_delta=river_eval["vs_champion_delta"],
        n_labeled=n_labeled,
        metrics={
            **river_eval,
            "champion_metrics": champ_recent,
            "challenger_metrics": river_metrics,
        },
        artifact_path=river_artifact,
    )
    db.add(river_snap)
    db.flush()
    results.append(
        ChallengerResultOut(snapshot_id=river_snap.id, **_result_fields(river_eval, task_type))
    )

    # --- LightGBM window challenger ---------------------------------------
    if n_labeled >= 50 and len(set(y_window.tolist())) >= (1 if task_type == "regression" else 2):
        model, _train_sl, test_sl = train_window_challenger(frame, y_window, task_type)
        y_test = y_window.iloc[test_sl]
        chall_pred = pd.Series(model.predict(frame.iloc[test_sl]))
        lgbm_metrics = compute_metrics(y_test, chall_pred, task_type=task_type)
        champ_test = compute_metrics(y_test, champ_window.iloc[test_sl], task_type=task_type)
        in_sample = len(y_test) == n_labeled
        lgbm_eval = evaluate_challenger(
            "lgbm",
            champ_test,
            lgbm_metrics,
            int(len(y_test)),
            task_type,
            config,
            extra={
                "evaluation_window": "final 20% temporal holdout"
                if not in_sample
                else "in-sample (small window)",
                "in_sample": in_sample,
            },
        )
        lgbm_artifact = _persist_model(settings, project_id, "lgbm", model)
    else:
        lgbm_eval = evaluate_challenger(
            "lgbm",
            champion_metrics,
            {},
            n_labeled,
            task_type,
            config,
            extra={"evaluation_window": "final 20% temporal holdout"},
        )
        lgbm_metrics = {}
        champ_test = champion_metrics
        lgbm_artifact = None
    lgbm_snap = ChallengerSnapshot(
        project_id=project_id,
        challenger_type="lgbm",
        rolling_metric=lgbm_metrics.get(primary) if lgbm_metrics else None,
        vs_champion_delta=lgbm_eval["vs_champion_delta"],
        n_labeled=n_labeled,
        metrics={**lgbm_eval, "champion_metrics": champ_test, "challenger_metrics": lgbm_metrics},
        artifact_path=lgbm_artifact,
    )
    db.add(lgbm_snap)
    db.flush()
    results.append(
        ChallengerResultOut(snapshot_id=lgbm_snap.id, **_result_fields(lgbm_eval, task_type))
    )

    db.commit()
    return ChallengerRunOut(
        n_labeled=n_labeled,
        n_total_rows=dataset.n_total_rows,
        window_rows=window,
        champion_metrics=champion_metrics,
        challengers=results,
    )


def _result_fields(evaluation: dict[str, Any], task_type: str) -> dict[str, Any]:
    return {
        "type": evaluation["type"],
        "status": evaluation["status"],
        "primary_metric": evaluation["primary_metric"],
        "champion_value": evaluation["champion_value"],
        "challenger_value": evaluation["challenger_value"],
        "vs_champion_delta": evaluation["vs_champion_delta"],
        "margin_required": evaluation["margin_required"],
        "beats_champion": evaluation["beats_champion"],
        "reason": evaluation.get("reason"),
    }


@router.get("", response_model=list[ChallengerSnapshotOut])
def list_challengers(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ChallengerSnapshot]:
    get_project_or_404(db, project_id)
    return (
        db.query(ChallengerSnapshot)
        .filter_by(project_id=project_id)
        .order_by(ChallengerSnapshot.id.desc())
        .limit(limit)
        .all()
    )


@router.post(
    "/{snapshot_id}/promote",
    response_model=ModelVersionOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def promote_challenger(
    project_id: int,
    snapshot_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    reset_reference: Annotated[bool, Query()] = False,
) -> ModelVersion:
    project_row = get_project_or_404(db, project_id)
    snapshot = db.get(ChallengerSnapshot, snapshot_id)
    if snapshot is None or snapshot.project_id != project_id:
        raise HTTPException(
            status_code=404, detail="Challenger snapshot not found for this project."
        )
    if not snapshot.artifact_path or not Path(snapshot.artifact_path).exists():
        raise HTTPException(
            status_code=409,
            detail="Challenger artifact is unavailable (insufficient data at run time?).",
        )

    champion = active_model_version(db, project_id)
    existing = (
        db.query(ModelVersion)
        .filter_by(project_id=project_id, name=f"promoted-{snapshot.challenger_type}")
        .count()
    )
    db.query(ModelVersion).filter_by(project_id=project_id, is_active=True).update(
        {ModelVersion.is_active: False}
    )
    promoted = ModelVersion(
        project_id=project_id,
        name=f"promoted-{snapshot.challenger_type}",
        version=str(existing + 1),
        artifact_path=snapshot.artifact_path,
        framework=snapshot.challenger_type,
        feature_schema=champion.feature_schema if champion else None,
        feature_importance=champion.feature_importance if champion else None,
        is_active=True,
    )
    db.add(promoted)
    db.commit()
    db.refresh(promoted)
    if reset_reference:
        _reset_reference_after_promotion(db, settings, project_row, promoted)
    return promoted


def _reset_reference_after_promotion(
    db: Session, settings: Settings, project: Any, promoted: ModelVersion
) -> None:
    """Optional re-baseline on promotion: register the most recent labeled
    batch as the new reference under the promoted model. Best-effort: the
    promotion itself has already committed, so failures only log."""
    import logging

    try:
        from modeldriftwatch.app.api.datasets import _register_reference, frame_from_batch
        from modeldriftwatch.app.db.models import Batch

        schema: dict[str, str] = promoted.feature_schema or {}
        if not schema:
            logging.getLogger(__name__).warning(
                "reset_reference skipped: promoted model has no feature_schema"
            )
            return
        batches = db.query(Batch).filter_by(project_id=project.id).order_by(Batch.id.desc()).all()
        for batch in batches:
            frame = frame_from_batch(db, batch, schema)
            target_cols = features_of_role(schema, "target")
            if not target_cols:
                continue
            if target_cols[0] not in frame.columns or frame[target_cols[0]].isna().all():
                continue
            _register_reference(
                db,
                settings,
                project,
                frame,
                raw_bytes=None,
                model_version_id=promoted.id,
                schema_override=schema,
            )
            return
        logging.getLogger(__name__).warning(
            "reset_reference: no labeled batch available for project %s", project.id
        )
    except Exception:
        logging.getLogger(__name__).exception("reset_reference after promotion failed")
