"""Batch upload → drift analysis → persisted drift run (synchronous in Phase 2)."""

import uuid
from dataclasses import asdict
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.helpers import get_project_or_404
from app.config import Settings
from app.db.models import Batch, DriftRun, FeatureDriftResult, Prediction
from app.db.repositories import latest_reference
from app.deps import get_app_settings, get_db, require_api_key
from app.schemas.ingestion import BatchOut, BatchUploadOut
from app.services.batch_analysis import run_batch_analysis
from app.services.drift.numerical import DriftConfig
from app.services.ingestion import (
    IngestionError,
    content_hash,
    features_of_role,
    numpy_nan_to_none,
    read_parquet,
    read_upload,
    write_parquet,
)

router = APIRouter(prefix="/projects/{project_id}/batches", tags=["batches"])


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


@router.post(
    "", response_model=BatchUploadOut, status_code=201, dependencies=[Depends(require_api_key)]
)
async def upload_batch(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File()],
) -> BatchUploadOut:
    get_project_or_404(db, project_id)
    reference_row = latest_reference(db, project_id)
    if reference_row is None:
        raise HTTPException(
            status_code=409, detail="No reference dataset registered for this project yet."
        )
    from app.db.models import ModelVersion

    model = (
        db.get(ModelVersion, reference_row.model_version_id)
        if reference_row.model_version_id
        else None
    )
    schema: dict[str, str] = (model.feature_schema if model else None) or {}
    importance_weights: dict[str, float] = {}
    if model is not None and isinstance(model.feature_importance, dict):
        importance_weights = dict(model.feature_importance.get("weights", {}))

    data = await file.read()
    try:
        frame = read_upload(data, file.filename or "", settings)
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
    )
    db.add(batch)
    db.flush()
    _mappings = _prediction_mappings(batch.id, frame, schema)
    for _offset in range(0, len(_mappings), 5000):
        db.bulk_insert_mappings(Prediction, _mappings[_offset : _offset + 5000])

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
        project_id=project_id,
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
    db.commit()
    # Phase 6: auto-evaluate recommendation for this run (failure must not fail the upload).
    try:
        from app.db.models import Project
        from app.services.recommend.engine import evaluate_and_persist

        project_row = db.get(Project, project_id)
        if project_row is not None:
            evaluate_and_persist(db, project_row, run, settings=settings)
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "recommendation evaluation failed for drift run %s", run.id
        )
    return BatchUploadOut(
        batch_id=batch.id,
        drift_run_id=run.id,
        row_count=len(frame),
        dataset_drift=result.dataset_drift,
        drifted_feature_share=result.drifted_feature_share,
        low_confidence=result.low_confidence,
        multivariate_anomaly_rate=run.multivariate_anomaly_rate,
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
