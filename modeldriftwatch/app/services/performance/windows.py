"""Window builders: labeled prediction rows / reference dataset → WindowData."""

from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from modeldriftwatch.app.db.models import Prediction
from modeldriftwatch.app.db.repositories import latest_reference
from modeldriftwatch.app.services.ingestion import features_of_role, read_parquet
from modeldriftwatch.app.services.performance.comparison import WindowData


def window_from_predictions(rows: list[Prediction], task_type: str, label: str) -> WindowData:
    labeled = [r for r in rows if r.label_float is not None or r.label_label is not None]
    y_true: list[Any] = []
    y_pred: list[Any] = []
    y_proba: list[Any] = []
    has_proba = all(r.prediction_proba is not None for r in labeled) and bool(labeled)
    for r in labeled:
        if task_type == "regression":
            y_true.append(
                float(r.label_float) if r.label_float is not None else float(str(r.label_label))
            )
            y_pred.append(float(r.prediction_float) if r.prediction_float is not None else np.nan)
        else:
            y_true.append(r.label_label if r.label_label is not None else str(r.label_float))
            if r.prediction_label is not None:
                y_pred.append(r.prediction_label)
            elif r.prediction_float is not None and float(r.prediction_float).is_integer():
                y_pred.append(str(int(r.prediction_float)))
            else:
                y_pred.append(r.prediction_float)
        if has_proba:
            y_proba.append(float(r.prediction_proba))  # type: ignore[arg-type]
    return WindowData(
        y_true=np.array(y_true, dtype=object),
        y_pred=np.array(y_pred, dtype=object),
        y_proba=np.array(y_proba, dtype=float) if has_proba else None,
        label=label,
    )


def window_from_reference(db: Session, project_id: int) -> tuple[WindowData, float]:
    """Baseline window from the reference Parquet (needs target + prediction roles)."""
    reference_row = latest_reference(db, project_id)
    empty = WindowData(
        np.array([], dtype=object), np.array([], dtype=object), label="reference (none)"
    )
    if reference_row is None:
        return empty, 0.0
    from modeldriftwatch.app.db.models import ModelVersion

    model = (
        db.get(ModelVersion, reference_row.model_version_id)
        if reference_row.model_version_id
        else None
    )
    schema: dict[str, str] = (model.feature_schema if model and model.feature_schema else {}) or {}
    targets = features_of_role(schema, "target")
    preds = [c for c in features_of_role(schema, "prediction") if "proba" not in c.lower()]
    probas = [c for c in features_of_role(schema, "prediction") if "proba" in c.lower()]
    if not targets or not preds:
        return WindowData(
            np.array([], dtype=object),
            np.array([], dtype=object),
            label="reference (no target/prediction)",
        ), 0.0
    frame = read_parquet(reference_row.storage_path)
    t_col, p_col = targets[0], preds[0]
    sub = frame[[t_col, p_col]].dropna()
    coverage = float(len(sub) / len(frame)) if len(frame) else 0.0
    return WindowData(
        y_true=sub[t_col].to_numpy(dtype=object),
        y_pred=sub[p_col].to_numpy(dtype=object),
        y_proba=frame.loc[sub.index, probas[0]].to_numpy(dtype=float) if probas else None,
        label="reference dataset",
    ), coverage
