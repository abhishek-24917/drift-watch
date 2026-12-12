"""Task-appropriate performance metrics (docs/methodology.md §7), via scikit-learn.

Undefined metrics (e.g. ROC-AUC with a single true class) return ``None`` rather
than raising — callers must surface them as unavailable, never as 0.
"""

import warnings
from typing import Any

import numpy as np
from sklearn import metrics as sk_metrics


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float | None]:
    y_true = y_true.astype(float)
    y_pred = y_pred.astype(float)
    nonzero = y_true != 0
    mape = (
        float(np.mean(np.abs((y_true[nonzero] - y_pred[nonzero]) / y_true[nonzero])) * 100)
        if nonzero.any()
        else None
    )
    denom = np.abs(y_true) + np.abs(y_pred)
    smape_terms = np.where(
        denom > 0, 2 * np.abs(y_pred - y_true) / np.where(denom > 0, denom, 1.0), 0.0
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r2 = float(sk_metrics.r2_score(y_true, y_pred)) if len(np.unique(y_true)) > 1 else None
    return {
        "mae": float(sk_metrics.mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(sk_metrics.mean_squared_error(y_true, y_pred))),
        "mape": mape,
        "smape": float(np.mean(smape_terms) * 100),
        "r2": r2,
    }


def _classification_metrics(
    y_true: np.ndarray, y_pred: np.ndarray, y_proba: np.ndarray | None, *, multiclass: bool
) -> dict[str, float | None]:
    out: dict[str, float | None] = {
        "accuracy": float(sk_metrics.accuracy_score(y_true, y_pred)),
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if multiclass:
            out["macro_f1"] = float(
                sk_metrics.f1_score(y_true, y_pred, average="macro", zero_division=0)
            )
        else:
            out["precision"] = float(sk_metrics.precision_score(y_true, y_pred, zero_division=0))
            out["recall"] = float(sk_metrics.recall_score(y_true, y_pred, zero_division=0))
            out["f1"] = float(sk_metrics.f1_score(y_true, y_pred, zero_division=0))
            out["brier"] = None
            out["roc_auc"] = None
            if y_proba is not None:
                pos = y_proba[:, -1] if y_proba.ndim == 2 else y_proba
                class_strs = {str(v) for v in np.unique(y_true).tolist()}
                if class_strs <= {"0", "1", "0.0", "1.0", "True", "False", "true", "false"}:
                    y_bin = np.array(
                        [1.0 if str(v) in {"1", "1.0", "True", "true"} else 0.0 for v in y_true],
                        dtype=float,
                    )
                    out["brier"] = float(np.mean((pos - y_bin) ** 2))
                    if len(np.unique(y_bin)) == 2:
                        try:
                            out["roc_auc"] = float(sk_metrics.roc_auc_score(y_bin, pos))
                        except (ValueError, TypeError):
                            out["roc_auc"] = None
        out["log_loss"] = None
        if y_proba is not None and y_proba.ndim == 2 and y_proba.shape[1] > 1:
            try:
                out["log_loss"] = float(
                    sk_metrics.log_loss(y_true, y_proba, labels=np.unique(y_true))
                )
            except (ValueError, TypeError):
                out["log_loss"] = None
        elif y_proba is not None and not multiclass and len(np.unique(y_true)) == 2:
            try:
                out["log_loss"] = float(
                    sk_metrics.log_loss(y_true, np.column_stack([1 - y_proba, y_proba]))
                )
            except (ValueError, TypeError):
                out["log_loss"] = None
    return out


def _normalize_class_labels(yt: np.ndarray, yp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Cast integral string labels ('0'/'1', '0.0'/'1.0') to int on both sides.

    CSV-submitted binary labels arrive as strings; sklearn's default
    ``pos_label=1`` then raises ValueError (found via the Elec2 case study).
    Non-numeric labels are returned unchanged.
    """

    def _as_int(values: np.ndarray) -> np.ndarray | None:
        out: list[int] = []
        for value in values.tolist():
            if isinstance(value, (bool, int, np.integer)) or (
                isinstance(value, float) and float(value).is_integer()
            ):
                out.append(int(value))
            elif isinstance(value, str):
                try:
                    out.append(int(float(value)) if float(value).is_integer() else -1)
                except ValueError:
                    return None
                if not float(value).is_integer():
                    return None
            else:
                return None
        return np.array(out, dtype=int)

    yt_int = _as_int(yt)
    yp_int = _as_int(yp)
    if yt_int is not None and yp_int is not None:
        return yt_int, yp_int
    return yt, yp


def compute_metrics(
    y_true: Any,
    y_pred: Any,
    y_proba: Any = None,
    task_type: str = "regression",
) -> dict[str, float | None]:
    """Compute metrics for one window. Inputs are array-likes of equal length."""
    yt = np.asarray(y_true)
    yp = np.asarray(y_pred)
    if yt.shape[0] != yp.shape[0]:
        raise ValueError("y_true and y_pred must have the same length")
    if yt.shape[0] == 0:
        return {}
    proba = None if y_proba is None else np.asarray(y_proba, dtype=float)
    if task_type == "regression":
        return _regression_metrics(yt.astype(float), yp.astype(float))
    multiclass = task_type == "multiclass" or len(np.unique(yt)) > 2
    # Object-dtype integer labels (parquet reads) are rejected by sklearn as
    # "unknown" targets; normalize integral labels for binary AND multiclass.
    yt, yp = _normalize_class_labels(yt, yp)
    return _classification_metrics(yt, yp, proba, multiclass=multiclass)


#: Metric whose degradation direction defines the headline comparison verdict.
PRIMARY_METRIC: dict[str, str] = {"regression": "rmse", "binary": "f1", "multiclass": "macro_f1"}
#: Metrics where higher = worse (positive delta after−before is degradation).
LOWER_IS_BETTER = {"mae", "rmse", "mape", "smape", "log_loss", "brier"}
