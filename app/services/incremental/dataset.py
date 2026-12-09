"""Assemble the labeled modeling dataset for challenger evaluation.

Rows come from stored batches in arrival order. Labels prefer the batch
Parquet's target column; otherwise delayed labels joined from the
``predictions`` table by row_key. Champion predictions likewise prefer the
Parquet prediction column, falling back to stored prediction rows.
Numeric features only (schema role == numerical).
"""

from dataclasses import dataclass
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app.db.models import Batch, Prediction
from app.db.repositories import active_model_version
from app.services.ingestion import features_of_role, read_parquet


@dataclass(frozen=True)
class LabeledDataset:
    features: pd.DataFrame
    y: pd.Series
    champion_pred: pd.Series
    n_total_rows: int


def collect_labeled_dataset(db: Session, project_id: int) -> LabeledDataset:
    model = active_model_version(db, project_id)
    schema: dict[str, str] = (model.feature_schema if model and model.feature_schema else {}) or {}
    numeric_features = features_of_role(schema, "numerical")
    target_cols = features_of_role(schema, "target")
    pred_cols = [c for c in features_of_role(schema, "prediction") if "proba" not in c.lower()]
    id_cols = features_of_role(schema, "id")

    batches = db.query(Batch).filter_by(project_id=project_id).order_by(Batch.id).all()
    frames: list[pd.DataFrame] = []
    ys: list[Any] = []
    preds: list[Any] = []
    n_total = 0
    for batch in batches:
        try:
            frame = read_parquet(batch.storage_path)
        except Exception:
            continue
        n_total += len(frame)
        usable = [c for c in numeric_features if c in frame.columns]
        if not usable:
            continue
        if target_cols and target_cols[0] in frame.columns:
            y_series = frame[target_cols[0]]
        else:
            db_labels = {
                p.row_key: (p.label_float if p.label_float is not None else p.label_label)
                for p in db.query(Prediction).filter_by(batch_id=batch.id).all()
            }
            key_col = id_cols[0] if id_cols and id_cols[0] in frame.columns else None
            if key_col is None:
                continue
            y_series = frame[key_col].astype(str).map(db_labels)
        if pred_cols and pred_cols[0] in frame.columns:
            pred_series = frame[pred_cols[0]]
        else:
            db_preds = {
                p.row_key: (
                    p.prediction_float if p.prediction_float is not None else p.prediction_label
                )
                for p in db.query(Prediction).filter_by(batch_id=batch.id).all()
            }
            key_col = id_cols[0] if id_cols and id_cols[0] in frame.columns else None
            if key_col is None:
                continue
            pred_series = frame[key_col].astype(str).map(db_preds)

        joined = pd.DataFrame({c: frame[c] for c in usable})
        joined["_y"] = y_series.to_numpy(dtype=object)
        joined["_pred"] = pred_series.to_numpy(dtype=object)
        joined = joined.dropna(subset=["_y", "_pred"])
        if joined.empty:
            continue
        frames.append(joined[usable].apply(pd.to_numeric, errors="coerce").dropna())
        keep = frames[-1].index
        ys.extend(joined.loc[keep, "_y"].tolist())
        preds.extend(joined.loc[keep, "_pred"].tolist())

    if not frames:
        empty = pd.DataFrame({c: pd.Series(dtype=float) for c in numeric_features})
        return LabeledDataset(empty, pd.Series(dtype=float), pd.Series(dtype=float), n_total)
    features_x = pd.concat(frames, ignore_index=True)
    return LabeledDataset(
        features=features_x,
        y=pd.Series(ys),
        champion_pred=pd.Series(preds),
        n_total_rows=n_total,
    )
