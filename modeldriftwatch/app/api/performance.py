"""Delayed labels, performance snapshots, before/after comparison.

Labels are joined by (batch_id, row_key). A batch may receive labels long
after its drift run — coverage and delay are tracked on the prediction rows.
Without labels every surface says so explicitly; performance is never inferred
from drift alone.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from modeldriftwatch.app.api.helpers import get_project_or_404
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Batch, PerformanceSnapshot, Prediction
from modeldriftwatch.app.deps import get_app_settings, get_db, require_api_key
from modeldriftwatch.app.schemas.performance import (
    ComparisonOut,
    LabelSubmissionOut,
    PerformanceSnapshotOut,
)
from modeldriftwatch.app.services.ingestion import (
    IngestionError,
    read_upload,
    read_upload_capped_sync,
)
from modeldriftwatch.app.services.performance.comparison import (
    PerformanceConfig,
    WindowData,
    compare_windows,
)
from modeldriftwatch.app.services.performance.metrics import compute_metrics
from modeldriftwatch.app.services.performance.windows import (
    window_from_predictions,
    window_from_reference,
)

router = APIRouter(prefix="/projects/{project_id}/performance", tags=["performance"])

MAX_BOOTSTRAP_NOTE = "comparison uses 1000 bootstrap resamples, seed 42"


def _predictions_for_batch(db: Session, batch_id: int) -> list[Prediction]:
    return db.query(Prediction).filter_by(batch_id=batch_id).order_by(Prediction.id).all()


def _refresh_snapshot(
    db: Session, project_id: int, batch: Batch, task_type: str
) -> PerformanceSnapshot:
    rows = _predictions_for_batch(db, batch.id)
    window = window_from_predictions(rows, task_type, label=f"batch {batch.id}")
    labeled = len(window.y_true)
    coverage = float(labeled / len(rows)) if rows else 0.0
    metrics = (
        compute_metrics(window.y_true, window.y_pred, window.y_proba, task_type) if labeled else {}
    )
    db.query(PerformanceSnapshot).filter_by(batch_id=batch.id).delete()
    snapshot = PerformanceSnapshot(
        project_id=project_id,
        batch_id=batch.id,
        window_start=batch.period_start or batch.received_at,
        window_end=batch.period_end or batch.received_at,
        metrics=metrics,
        n_labeled=labeled,
        label_coverage=coverage,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


@router.post(
    "/labels",
    response_model=LabelSubmissionOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def submit_labels(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File()],
    batch_id: Annotated[int | None, Form()] = None,
) -> LabelSubmissionOut:
    project = get_project_or_404(db, project_id)
    try:
        data, filename = read_upload_capped_sync(file, settings)
        frame = read_upload(data, filename, settings)
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    lower_cols = {str(c).strip().lower(): c for c in frame.columns}
    if "row_key" not in lower_cols:
        raise HTTPException(status_code=422, detail="Labels file must contain a 'row_key' column.")
    label_col = lower_cols.get("label") or lower_cols.get("target")
    if label_col is None:
        raise HTTPException(
            status_code=422, detail="Labels file must contain a 'label' (or 'target') column."
        )
    batch_col = lower_cols.get("batch_id")

    records = frame.to_dict("records")
    batch_ids: set[int] = set()
    for record in records:
        bid = record.get(batch_col) if batch_col else batch_id
        if bid is None or (isinstance(bid, float) and np.isnan(bid)):
            raise HTTPException(
                status_code=422, detail="Each label row needs a batch_id (column or form field)."
            )
        batch_ids.add(int(bid))

    now = datetime.now(UTC)
    index: dict[tuple[int, str], Prediction] = {}
    for bid in batch_ids:
        batch = db.get(Batch, bid)
        if batch is None or batch.project_id != project_id:
            raise HTTPException(status_code=404, detail=f"Batch {bid} not found for this project.")
        for pred in _predictions_for_batch(db, bid):
            index[(bid, pred.row_key)] = pred

    matched = unmatched = 0
    for record in records:
        bid = int(record.get(batch_col) if batch_col else batch_id)  # type: ignore[arg-type]
        key = (bid, str(record[lower_cols["row_key"]]))
        matched_pred = index.get(key)
        if matched_pred is None:
            unmatched += 1
            continue
        value = record[label_col]
        matched_pred.label_received_at = now
        if project.task_type == "regression":
            try:
                matched_pred.label_float = float(value)
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=422, detail=f"Label '{value}' is not numeric for regression."
                ) from exc
            matched_pred.label_label = str(value)
        else:
            matched_pred.label_label = str(value)
            try:
                matched_pred.label_float = float(value)
            except (TypeError, ValueError):
                matched_pred.label_float = None
        matched += 1
    db.commit()

    snapshots_created = 0
    for bid in sorted(batch_ids):
        batch = db.get(Batch, bid)
        if batch is not None:
            _refresh_snapshot(db, project_id, batch, project.task_type)
            snapshots_created += 1
    db.commit()
    return LabelSubmissionOut(
        matched=matched,
        unmatched=unmatched,
        batches=sorted(batch_ids),
        snapshots_created=snapshots_created,
    )


@router.get("", response_model=list[PerformanceSnapshotOut])
def list_snapshots(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[PerformanceSnapshot]:
    get_project_or_404(db, project_id)
    return (
        db.query(PerformanceSnapshot)
        .filter_by(project_id=project_id)
        .order_by(PerformanceSnapshot.id.desc())
        .limit(limit)
        .all()
    )


@router.get("/comparison", response_model=ComparisonOut)
def performance_comparison(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    baseline_batch_id: Annotated[int | None, Query()] = None,
    current_batch_id: Annotated[int | None, Query()] = None,
) -> ComparisonOut:
    project = get_project_or_404(db, project_id)
    task_type = project.task_type

    if baseline_batch_id is not None:
        brows = _predictions_for_batch(db, baseline_batch_id)
        baseline = window_from_predictions(brows, task_type, label=f"batch {baseline_batch_id}")
        baseline_info: dict[str, Any] = {
            "label_coverage": float(len(baseline.y_true) / len(brows)) if brows else 0.0
        }
    else:
        baseline, ref_coverage = window_from_reference(db, project_id)
        baseline_info = {"label_coverage": ref_coverage}

    if current_batch_id is not None:
        crows = _predictions_for_batch(db, current_batch_id)
        current = window_from_predictions(crows, task_type, label=f"batch {current_batch_id}")
        current_info: dict[str, Any] = {
            "label_coverage": float(len(current.y_true) / len(crows)) if crows else 0.0
        }
    else:
        # Latest batch that has any labeled predictions, if one exists.
        labeled_batch: Batch | None = None
        candidates = (
            db.query(Batch).filter_by(project_id=project_id).order_by(Batch.id.desc()).all()
        )
        for cand in candidates:
            rows = _predictions_for_batch(db, cand.id)
            if any(r.label_float is not None or r.label_label is not None for r in rows):
                labeled_batch = cand
                current = window_from_predictions(rows, task_type, label=f"batch {cand.id}")
                current_info = {
                    "label_coverage": float(len(current.y_true) / len(rows)) if rows else 0.0
                }
                break
        if labeled_batch is None:
            current = WindowData(
                np.array([], dtype=object), np.array([], dtype=object), label="no labeled batch"
            )
            current_info = {"label_coverage": 0.0}

    result = compare_windows(baseline, current, task_type=task_type, config=PerformanceConfig())
    result["baseline"].update(baseline_info)
    result["current"].update(current_info)
    result["baseline"]["note"] = MAX_BOOTSTRAP_NOTE
    return ComparisonOut(**result)
