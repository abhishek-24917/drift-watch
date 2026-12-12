"""Reference dataset registration: stats + Isolation Forest + importance, cached once."""

import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from modeldriftwatch.app.api.helpers import get_project_or_404, parse_schema_json
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import ModelVersion, ReferenceDataset
from modeldriftwatch.app.db.repositories import latest_reference
from modeldriftwatch.app.deps import get_app_settings, get_db, require_api_key
from modeldriftwatch.app.schemas.ingestion import RebaselineRequest, ReferenceDatasetOut
from modeldriftwatch.app.services.drift.multivariate import train_isolation_forest
from modeldriftwatch.app.services.ingestion import (
    IngestionError,
    compute_feature_importance,
    compute_reference_stats,
    content_hash,
    features_of_role,
    infer_feature_schema,
    read_parquet,
    read_upload,
    read_upload_capped_sync,
    write_parquet,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["datasets"])


def _resolve_model(
    db: Session, project_id: int, model_version_id: int | None, schema: dict[str, str] | None
) -> ModelVersion:
    if model_version_id is not None:
        model = db.get(ModelVersion, model_version_id)
        if model is None or model.project_id != project_id:
            raise HTTPException(status_code=404, detail="Model version not found for this project.")
        return model
    model = (
        db.query(ModelVersion)
        .filter_by(project_id=project_id, name="model-less", version="1")
        .first()
    )
    if model is None:
        model = ModelVersion(project_id=project_id, name="model-less", version="1", is_active=True)
        db.add(model)
        db.flush()
    return model


def _reference_out(reference: ReferenceDataset) -> ReferenceDatasetOut:
    return ReferenceDatasetOut(
        id=reference.id,
        project_id=reference.project_id,
        model_version_id=reference.model_version_id,
        row_count=reference.row_count,
        content_hash=reference.content_hash,
        anomaly_score_threshold=reference.anomaly_score_threshold,
        has_isolation_forest=reference.isolation_forest_path is not None,
    )


def _register_reference(
    db: Session,
    settings: Settings,
    project: Any,
    frame: Any,
    *,
    raw_bytes: bytes | None = None,
    model_version_id: int | None = None,
    schema_override: dict[str, str] | None = None,
) -> ReferenceDataset:
    """Store frame as the project's (new latest) reference: stats, importance,
    isolation forest, model schema — shared by upload and re-baseline paths."""
    model = _resolve_model(db, project.id, model_version_id, schema_override)
    schema = schema_override or (model.feature_schema or {}) or infer_feature_schema(frame)
    missing = [c for c in schema if c not in frame.columns]
    if missing:
        raise HTTPException(
            status_code=422, detail=f"Reference data is missing schema columns: {missing}"
        )
    dest = (
        settings.storage_dir
        / "projects"
        / str(project.id)
        / "reference"
        / f"{uuid.uuid4().hex[:16]}.parquet"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_parquet(frame, dest)
    digest = content_hash(raw_bytes if raw_bytes is not None else dest.read_bytes())

    stats = compute_reference_stats(frame, schema)
    importance = compute_feature_importance(frame, schema, task_type=project.task_type)
    reference = ReferenceDataset(
        project_id=project.id,
        model_version_id=model.id,
        storage_path=str(dest),
        row_count=len(frame),
        content_hash=digest,
        stats_json={"features": stats, "n_rows": len(frame)},
    )
    db.add(reference)
    db.flush()

    numeric_features = [c for c in features_of_role(schema, "numerical") if c in frame.columns]
    if numeric_features and len(frame) >= 20:
        forest_path = (
            settings.storage_dir
            / "projects"
            / str(project.id)
            / "reference"
            / f"reference_{reference.id}_isolation_forest.joblib"
        )
        threshold, path_str = train_isolation_forest(frame, numeric_features, Path(forest_path))
        reference.isolation_forest_path = path_str
        reference.anomaly_score_threshold = threshold

    model.feature_schema = schema
    model.feature_importance = {"method": importance.method, "weights": importance.weights}
    db.commit()
    db.refresh(reference)
    return reference


def frame_from_batch(db: Session, batch: Any, schema: dict[str, str]) -> Any:
    """Load a batch's stored frame, merging delayed DB labels into the target
    column when the scored parquet has none (labels arrived after scoring)."""
    frame = read_parquet(batch.storage_path)
    target_cols = features_of_role(schema, "target")
    if target_cols and target_cols[0] not in frame.columns:
        from modeldriftwatch.app.db.models import Prediction

        labels = {
            p.row_key: (p.label_float if p.label_float is not None else p.label_label)
            for p in db.query(Prediction).filter_by(batch_id=batch.id).all()
            if p.label_float is not None or p.label_label is not None
        }
        id_cols = features_of_role(schema, "id")
        if id_cols and id_cols[0] in frame.columns:
            frame[target_cols[0]] = frame[id_cols[0]].astype(str).map(labels)
    return frame


@router.post(
    "/reference",
    response_model=ReferenceDatasetOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def upload_reference(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File()],
    model_version_id: Annotated[int | None, Form()] = None,
    feature_schema: Annotated[str | None, Form()] = None,
) -> ReferenceDatasetOut:
    project = get_project_or_404(db, project_id)
    try:
        data, filename = read_upload_capped_sync(file, settings)
        frame = read_upload(data, filename, settings)
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    reference = _register_reference(
        db,
        settings,
        project,
        frame,
        raw_bytes=data,
        model_version_id=model_version_id,
        schema_override=parse_schema_json(feature_schema),
    )
    return _reference_out(reference)


@router.get("/reference", response_model=ReferenceDatasetOut | None)
def get_reference(
    project_id: int, db: Annotated[Session, Depends(get_db)]
) -> ReferenceDatasetOut | None:
    get_project_or_404(db, project_id)
    reference = latest_reference(db, project_id)
    if reference is None:
        return None
    return _reference_out(reference)


@router.post(
    "/reference/from-batch",
    response_model=ReferenceDatasetOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def rebaseline_from_batch(
    project_id: int,
    payload: RebaselineRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ReferenceDatasetOut:
    """Re-baseline: register an existing (labeled) batch as the new reference."""
    from modeldriftwatch.app.db.models import Batch

    project = get_project_or_404(db, project_id)
    batch = db.get(Batch, payload.batch_id)
    if batch is None or batch.project_id != project_id:
        raise HTTPException(status_code=404, detail="Batch not found for this project.")
    model = _resolve_model(db, project_id, None, None)
    schema: dict[str, str] = (model.feature_schema or {}) or {}
    frame = frame_from_batch(db, batch, schema)
    if not schema:
        schema = infer_feature_schema(frame)
    target_cols = features_of_role(schema, "target")
    if target_cols and (target_cols[0] not in frame.columns or frame[target_cols[0]].isna().all()):
        raise HTTPException(
            status_code=422,
            detail="Batch has no labeled target values to re-baseline from; submit labels first.",
        )
    reference = _register_reference(
        db,
        settings,
        project,
        frame,
        raw_bytes=None,
        model_version_id=model.id,
        schema_override=schema,
    )
    return _reference_out(reference)
