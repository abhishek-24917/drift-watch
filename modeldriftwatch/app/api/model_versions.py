"""Model version registration.

Model-less mode is the default: register metadata + schema with NO artifact.
Uploading a pickle/joblib artifact is gated by ALLOW_MODEL_UPLOAD (RCE risk)
and, even when allowed locally, the artifact is stored but never loaded or
executed by ModelDriftWatch in Phase 2 (subprocess loading is Phase 10 hardening).
"""

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from modeldriftwatch.app.api.helpers import get_project_or_404, parse_schema_json
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import ModelVersion
from modeldriftwatch.app.deps import get_app_settings, get_db, require_api_key
from modeldriftwatch.app.schemas.ingestion import ModelVersionOut
from modeldriftwatch.app.services.ingestion import IngestionError, read_upload_capped

router = APIRouter(prefix="/projects/{project_id}/models", tags=["models"])

MODEL_EXTENSIONS = {".pkl", ".joblib", ".onnx", ".pmml"}


@router.post(
    "",
    response_model=ModelVersionOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
async def create_model_version(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    name: Annotated[str, Form()],
    version: Annotated[str, Form()] = "1",
    framework: Annotated[str | None, Form()] = None,
    feature_schema: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> ModelVersion:
    get_project_or_404(db, project_id)
    schema = parse_schema_json(feature_schema)
    if db.query(ModelVersion).filter_by(project_id=project_id, name=name, version=version).first():
        raise HTTPException(
            status_code=409, detail="Model version already exists for this project."
        )

    artifact_path: str | None = None
    if file is not None and file.filename:
        if not settings.allow_model_upload:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Model file upload is disabled (ALLOW_MODEL_UPLOAD=false) because loading "
                    "pickle/joblib artifacts executes arbitrary code. Use model-less mode: "
                    "upload reference data with a prediction column instead."
                ),
            )
        suffix = Path(file.filename).suffix.lower()
        if suffix not in MODEL_EXTENSIONS:
            raise HTTPException(status_code=422, detail=f"Unsupported model file type '{suffix}'.")
        try:
            data, _filename = await read_upload_capped(file, settings)
        except IngestionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        dest = (
            settings.storage_dir
            / "projects"
            / str(project_id)
            / "models"
            / f"{uuid.uuid4().hex}{suffix}"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        artifact_path = str(dest)

    # New version becomes the active one for the project.
    db.query(ModelVersion).filter_by(project_id=project_id, is_active=True).update(
        {ModelVersion.is_active: False}
    )
    model = ModelVersion(
        project_id=project_id,
        name=name,
        version=version,
        framework=framework,
        artifact_path=artifact_path,
        feature_schema=schema,
        is_active=True,
    )
    db.add(model)
    db.commit()
    db.refresh(model)
    return model


@router.get("", response_model=list[ModelVersionOut])
def list_model_versions(
    project_id: int, db: Annotated[Session, Depends(get_db)]
) -> list[ModelVersion]:
    get_project_or_404(db, project_id)
    return db.query(ModelVersion).filter_by(project_id=project_id).order_by(ModelVersion.id).all()
