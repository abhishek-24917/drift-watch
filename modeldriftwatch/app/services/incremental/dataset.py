"""Assemble the labeled modeling dataset for challenger evaluation.

Rows come from stored batches in arrival order. Labels prefer the batch
Parquet's target column; otherwise delayed labels joined from the
``predictions`` table by row_key. Champion predictions likewise prefer the
Parquet prediction column, falling back to stored prediction rows.
Numeric features are used as-is; categorical features are one-hot encoded
(columns with more than ``MAX_CATEGORIES`` distinct values are dropped —
an explicit, documented cap so a free-text column cannot explode the
challenger feature space).
"""

from dataclasses import dataclass

import pandas as pd
from sqlalchemy.orm import Session

from modeldriftwatch.app.db.models import Batch, Prediction
from modeldriftwatch.app.db.repositories import active_model_version
from modeldriftwatch.app.services.ingestion import features_of_role, read_parquet

MAX_CATEGORIES = 50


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
    categorical_features = features_of_role(schema, "categorical")
    target_cols = features_of_role(schema, "target")
    pred_cols = [c for c in features_of_role(schema, "prediction") if "proba" not in c.lower()]
    id_cols = features_of_role(schema, "id")

    batches = db.query(Batch).filter_by(project_id=project_id).order_by(Batch.id).all()
    frames: list[pd.DataFrame] = []
    n_total = 0
    for batch in batches:
        try:
            frame = read_parquet(batch.storage_path)
        except Exception:
            continue
        n_total += len(frame)
        usable_numeric = [c for c in numeric_features if c in frame.columns]
        usable_categorical = [c for c in categorical_features if c in frame.columns]
        if not usable_numeric and not usable_categorical:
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

        joined = pd.DataFrame({c: frame[c] for c in usable_numeric})
        for col in usable_categorical:
            joined[col] = (
                frame[col].astype(object).where(frame[col].notna(), "__missing__").astype(str)
            )
        joined["_y"] = y_series.to_numpy(dtype=object)
        joined["_pred"] = pred_series.to_numpy(dtype=object)
        joined = joined.dropna(subset=["_y", "_pred"])
        if joined.empty:
            continue
        frames.append(joined)

    if not frames:
        empty = pd.DataFrame({c: pd.Series(dtype=float) for c in numeric_features})
        return LabeledDataset(empty, pd.Series(dtype=float), pd.Series(dtype=float), n_total)

    combined = pd.concat(frames, ignore_index=True)
    ys_all = combined["_y"].reset_index(drop=True)
    preds_all = combined["_pred"].reset_index(drop=True)

    parts: list[pd.DataFrame] = []
    keep_mask = pd.Series(True, index=combined.index)
    if numeric_features:
        present_numeric = [c for c in numeric_features if c in combined.columns]
        numeric_block = combined.reindex(columns=present_numeric).apply(
            pd.to_numeric, errors="coerce"
        )
        keep_mask &= numeric_block.notna().all(axis=1)
        parts.append(numeric_block)
    for col in categorical_features:
        if col not in combined.columns:
            continue
        if int(combined[col].nunique()) > MAX_CATEGORIES:
            continue  # documented cap: drop near-unique/free-text columns
        parts.append(pd.get_dummies(combined[col], prefix=col, dtype=float))
    if not parts:
        empty = pd.DataFrame({c: pd.Series(dtype=float) for c in numeric_features})
        return LabeledDataset(empty, pd.Series(dtype=float), pd.Series(dtype=float), n_total)

    features_x = pd.concat(parts, axis=1).loc[keep_mask].reset_index(drop=True)
    return LabeledDataset(
        features=features_x,
        y=_numeric_if_clean(ys_all.loc[keep_mask]),
        champion_pred=_numeric_if_clean(preds_all.loc[keep_mask]),
        n_total_rows=n_total,
    )


def _numeric_if_clean(series: pd.Series) -> pd.Series:
    """Cast to numeric dtype when every non-null value parses as a number.

    Labels joined from stored batches are object-dtype even when numeric;
    LightGBM rejects object-dtype targets outright. Genuinely non-numeric
    (categorical) labels are returned unchanged.
    """
    converted = pd.to_numeric(series, errors="coerce")
    mask = series.notna()
    if bool((converted.notna() | ~mask).all()):
        return converted.reset_index(drop=True)
    return series.reset_index(drop=True)
