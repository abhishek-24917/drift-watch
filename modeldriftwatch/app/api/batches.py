"""Batch upload → drift analysis → persisted drift run.

Default path is synchronous (analysis inline, Phase 2 behavior). Opt-in
``?async=true`` persists the batch as ``pending`` and runs the same analysis
in a background task (status lifecycle on the batch row; poll
``GET /batches/{batch_id}``) — for very large frames where holding the
request open is impractical.
"""

import logging
import uuid
from dataclasses import asdict
from typing import Annotated, Any

import numpy as np
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from sqlalchemy.orm import Session, sessionmaker

from modeldriftwatch.app.api.helpers import get_project_or_404
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import (
    Batch,
    DriftRun,
    FeatureDriftResult,
    Prediction,
    ReferenceDataset,
)
from modeldriftwatch.app.db.repositories import latest_reference
from modeldriftwatch.app.deps import get_app_settings, get_db, require_api_key
from modeldriftwatch.app.schemas.ingestion import BatchOut, BatchUploadOut
from modeldriftwatch.app.services.batch_analysis import run_batch_analysis
from modeldriftwatch.app.services.drift.numerical import DriftConfig
from modeldriftwatch.app.services.ingestion import (
    IngestionError,
    content_hash,
    features_of_role,
    numpy_nan_to_none,
    read_parquet,
    read_upload,
    read_upload_capped_sync,
    write_parquet,
)

router = APIRouter(prefix="/projects/{project_id}/batches", tags=["batches"])

logger = logging.getLogger(__name__)


def _prediction_mappings(batch_id: int, frame: Any, schema: dict[str, str]) -> list[dict[str, Any]]:
    """Vectorized prediction-row construction (bulk-insert friendly; no per-row ORM)."""
    id_cols = features_of_role(schema, "id")
    pred_cols = features_of_role(schema, "prediction")
    proba_cols = [c for c in pred_cols if "proba" in c.lower()]
    pred_col = pred_cols[0] if pred_cols else None
    n = len(frame)
    row_keys = (
        frame[id_cols[0]].astype(str).tolist()
        if id_cols and id_cols[0] in frame.columns
        else [str(i) for i in range(n)]
    )
    pred_values = frame[pred_col].tolist() if pred_col and pred_col in frame.columns else [None] * n
    proba_values = (
        frame[proba_cols[0]].tolist()
        if proba_cols and proba_cols[0] in frame.columns
        else [None] * n
    )
    mappings: list[dict[str, Any]] = []
    for row_key, value, pv in zip(row_keys, pred_values, proba_values, strict=True):
        pred_float: float | None = None
        pred_label: str | None = None
        if isinstance(value, (int, float, np.integer, np.floating)) and np.isfinite(float(value)):
            pred_float = float(value)
        elif value is not None and not (isinstance(value, float) and np.isnan(value)):
            pred_label = str(value)
        proba = (
            numpy_nan_to_none(float(pv))
            if isinstance(pv, (int, float, np.integer, np.floating))
            else None
        )
        mappings.append(
            {
                "batch_id": batch_id,
                "row_key": row_key,
                "prediction_float": pred_float,
                "prediction_label": pred_label,
                "prediction_proba": proba,
            }
        )
    return mappings


def _resolve_schema_weights(
    db: Session, reference_row: ReferenceDataset
) -> tuple[dict[str, str], dict[str, float]]:
    from modeldriftwatch.app.db.models import ModelVersion

    model = (
        db.get(ModelVersion, reference_row.model_version_id)
        if reference_row.model_version_id
        else None
    )
    schema: dict[str, str] = (model.feature_schema if model else None) or {}
    importance_weights: dict[str, float] = {}
    if model is not None and isinstance(model.feature_importance, dict):
        importance_weights = dict(model.feature_importance.get("weights", {}))
    return schema, importance_weights


def _persist_analysis(
    db: Session,
    *,
    batch: Batch,
    reference_row: ReferenceDataset,
    frame: Any,
    schema: dict[str, str],
    importance_weights: dict[str, float],
) -> DriftRun:
    """Run batch analysis and flush DriftRun + feature rows (caller commits)."""
    reference_frame = read_parquet(reference_row.storage_path)
    config = DriftConfig()
    analysis = run_batch_analysis(
        reference_frame,
        frame,
        schema,
        importance_weights,
        config,
        reference_row.isolation_forest_path,
        reference_row.anomaly_score_threshold,
    )
    result = analysis.data_drift
    run = DriftRun(
        batch_id=batch.id,
        project_id=batch.project_id,
        reference_dataset_id=reference_row.id,
        config_snapshot=asdict(config),
        dataset_drift=result.dataset_drift,
        drifted_feature_share=result.drifted_feature_share,
        low_confidence=result.low_confidence,
        prediction_drift=analysis.prediction_drift,
        multivariate_anomaly_rate=(
            analysis.multivariate.anomaly_rate if analysis.multivariate else None
        ),
        multivariate_details=(
            {
                "binomial_p_value": analysis.multivariate.binomial_p_value,
                "threshold": analysis.multivariate.threshold,
                "n_anomalous": analysis.multivariate.n_anomalous,
                "n_rows": analysis.multivariate.n_rows,
                "top_features": analysis.multivariate.top_features,
            }
            if analysis.multivariate
            else None
        ),
        quality_findings=[
            {
                "check": f.check,
                "feature": f.feature,
                "severity": f.severity,
                "message": f.message,
                "details": f.details,
            }
            for f in result.quality_findings
        ],
    )
    db.add(run)
    db.flush()
    for feat in result.feature_results:
        db.add(
            FeatureDriftResult(
                drift_run_id=run.id,
                feature=feat.feature,
                role=schema.get(feat.feature),
                test=feat.test,
                statistic=numpy_nan_to_none(feat.statistic) or 0.0,
                p_value=numpy_nan_to_none(feat.p_value),
                p_value_adjusted=feat.p_value_adjusted,
                psi=numpy_nan_to_none(feat.psi),
                effect_size=numpy_nan_to_none(feat.effect_size),
                drifted=feat.drifted,
                severity=feat.severity,
                importance_weight=feat.importance_weight,
                unseen_category_rate=feat.unseen_category_rate,
            )
        )
    db.flush()
    return run


def _evaluate_recommendation(
    db: Session, project_id: int, run: DriftRun, settings: Settings
) -> None:
    """Auto-evaluate after analysis; failure must not fail the batch."""
    try:
        from modeldriftwatch.app.db.models import Project
        from modeldriftwatch.app.services.recommend.engine import evaluate_and_persist

        project_row = db.get(Project, project_id)
        if project_row is not None:
            evaluate_and_persist(db, project_row, run, settings=settings)
    except Exception:
        logger.exception("recommendation evaluation failed for drift run %s", run.id)


def _run_analysis_job(
    session_factory: sessionmaker[Session], batch_id: int, settings: Settings
) -> None:
    """Background analysis for ?async=true uploads (own session + lifecycle)."""
    session = session_factory()
    try:
        batch = session.get(Batch, batch_id)
        if batch is None:
            logger.error("analysis job: batch %s not found", batch_id)
            return
        batch.status = "processing"
        session.commit()
        reference_row = (
            session.get(ReferenceDataset, batch.reference_dataset_id)
            if batch.reference_dataset_id
            else latest_reference(session, batch.project_id)
        )
        if reference_row is None:
            raise RuntimeError("no reference dataset for background batch analysis")
        frame = read_parquet(batch.storage_path)
        schema, importance_weights = _resolve_schema_weights(session, reference_row)
        run = _persist_analysis(
            session,
            batch=batch,
            reference_row=reference_row,
            frame=frame,
            schema=schema,
            importance_weights=importance_weights,
        )
        batch.status = "completed"
        session.commit()
        _evaluate_recommendation(session, batch.project_id, run, settings)
    except Exception as exc:
        session.rollback()
        batch = session.get(Batch, batch_id)
        if batch is not None:
            batch.status = "failed"
            batch.error_message = f"{type(exc).__name__}: {exc}"[:1000]
            session.commit()
        logger.exception("background batch analysis failed for batch %s", batch_id)
    finally:
        session.close()


@router.post(
    "", response_model=BatchUploadOut, status_code=201, dependencies=[Depends(require_api_key)]
)
def upload_batch(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File()],
    background_tasks: BackgroundTasks,
    request: Request,
    async_mode: Annotated[bool, Query(alias="async")] = False,
) -> BatchUploadOut:
    get_project_or_404(db, project_id)
    reference_row = latest_reference(db, project_id)
    if reference_row is None:
        raise HTTPException(
            status_code=409, detail="No reference dataset registered for this project yet."
        )
    schema, importance_weights = _resolve_schema_weights(db, reference_row)

    try:
        data, filename = read_upload_capped_sync(file, settings)
        frame = read_upload(data, filename, settings)
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    required = features_of_role(schema, "numerical") + features_of_role(schema, "categorical")
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise HTTPException(
            status_code=422, detail=f"Batch is missing required feature columns: {missing}"
        )

    digest = content_hash(data)
    dest = (
        settings.storage_dir
        / "projects"
        / str(project_id)
        / "batches"
        / f"{digest[:16]}_{uuid.uuid4().hex}.parquet"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_parquet(frame, dest)

    batch = Batch(
        project_id=project_id,
        model_version_id=reference_row.model_version_id,
        row_count=len(frame),
        source="upload",
        storage_path=str(dest),
        content_hash=digest,
        reference_dataset_id=reference_row.id,
        status="pending" if async_mode else "processing",
    )
    db.add(batch)
    db.flush()
    _mappings = _prediction_mappings(batch.id, frame, schema)
    for _offset in range(0, len(_mappings), 5000):
        db.bulk_insert_mappings(Prediction, _mappings[_offset : _offset + 5000])

    if async_mode:
        db.commit()
        factory: sessionmaker[Session] = request.app.state.session_factory
        background_tasks.add_task(_run_analysis_job, factory, batch.id, settings)
        return BatchUploadOut(
            batch_id=batch.id,
            drift_run_id=None,
            row_count=len(frame),
            status="pending",
        )

    run = _persist_analysis(
        db,
        batch=batch,
        reference_row=reference_row,
        frame=frame,
        schema=schema,
        importance_weights=importance_weights,
    )
    batch.status = "completed"
    db.commit()
    _evaluate_recommendation(db, project_id, run, settings)
    return BatchUploadOut(
        batch_id=batch.id,
        drift_run_id=run.id,
        row_count=len(frame),
        dataset_drift=run.dataset_drift,
        drifted_feature_share=run.drifted_feature_share,
        low_confidence=run.low_confidence,
        multivariate_anomaly_rate=run.multivariate_anomaly_rate,
        status="completed",
    )


@router.get("", response_model=list[BatchOut])
def list_batches(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Batch]:
    get_project_or_404(db, project_id)
    return (
        db.query(Batch)
        .filter_by(project_id=project_id)
        .order_by(Batch.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/{batch_id}", response_model=BatchOut)
def get_batch(project_id: int, batch_id: int, db: Annotated[Session, Depends(get_db)]) -> Batch:
    get_project_or_404(db, project_id)
    batch = db.get(Batch, batch_id)
    if batch is None or batch.project_id != project_id:
        raise HTTPException(status_code=404, detail="Batch not found for this project.")
    return batch
