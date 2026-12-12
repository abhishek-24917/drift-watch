"""Reference dataset registration: stats + Isolation Forest + importance, cached once."""

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.helpers import get_project_or_404, parse_schema_json
from app.config import Settings
from app.db.models import ModelVersion, ReferenceDataset
from app.db.repositories import latest_reference
from app.deps import get_app_settings, get_db, require_api_key
from app.schemas.ingestion import ReferenceDatasetOut
from app.services.drift.multivariate import train_isolation_forest
from app.services.ingestion import (
    IngestionError,
    compute_feature_importance,
    compute_reference_stats,
    content_hash,
    features_of_role,
    infer_feature_schema,
    read_upload,
    read_upload_capped,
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


@router.post(
    "/reference",
    response_model=ReferenceDatasetOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
async def upload_reference(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File()],
    model_version_id: Annotated[int | None, Form()] = None,
    feature_schema: Annotated[str | None, Form()] = None,
) -> ReferenceDatasetOut:
    project = get_project_or_404(db, project_id)
    try:
        data, filename = await read_upload_capped(file, settings)
        frame = read_upload(data, filename, settings)
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    model = _resolve_model(db, project_id, model_version_id, parse_schema_json(feature_schema))
    schema = (
        parse_schema_json(feature_schema)
        or (model.feature_schema or {})
        or infer_feature_schema(frame)
    )
    missing = [c for c in schema if c not in frame.columns]
    if missing:
        raise HTTPException(
            status_code=422, detail=f"Reference data is missing schema columns: {missing}"
        )

    digest = content_hash(data)
    dest = (
        settings.storage_dir
        / "projects"
        / str(project_id)
        / "reference"
        / f"{digest[:16]}_{uuid.uuid4().hex}.parquet"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_parquet(frame, dest)

    stats = compute_reference_stats(frame, schema)
    importance = compute_feature_importance(frame, schema, task_type=project.task_type)

    reference = ReferenceDataset(
        project_id=project_id,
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
            / str(project_id)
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
    return ReferenceDatasetOut(
        id=reference.id,
        project_id=reference.project_id,
        model_version_id=reference.model_version_id,
        row_count=reference.row_count,
        content_hash=reference.content_hash,
        anomaly_score_threshold=reference.anomaly_score_threshold,
        has_isolation_forest=reference.isolation_forest_path is not None,
    )


@router.get("/reference", response_model=ReferenceDatasetOut | None)
def get_reference(
    project_id: int, db: Annotated[Session, Depends(get_db)]
) -> ReferenceDatasetOut | None:
    get_project_or_404(db, project_id)
    reference = latest_reference(db, project_id)
    if reference is None:
        return None
    return ReferenceDatasetOut(
        id=reference.id,
        project_id=reference.project_id,
        model_version_id=reference.model_version_id,
        row_count=reference.row_count,
        content_hash=reference.content_hash,
        anomaly_score_threshold=reference.anomaly_score_threshold,
        has_isolation_forest=reference.isolation_forest_path is not None,
    )
