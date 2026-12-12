"""LightGBM sliding-window challenger.

Trained on the first 80% of the labeled window and evaluated on the final
20% (temporal split — evaluating on training rows would flatter the
challenger). Small windows (<100 rows) train on all rows and evaluate
in-sample, flagged ``in_sample=True`` in the result so the UI can caveat it.
"""

from typing import Any

import pandas as pd

from modeldriftwatch.app.optional import missing_extra_error


def temporal_split(n: int) -> tuple[Any, Any]:
    """Indices for train/test halves of a chronological window."""
    if n >= 100:
        cut = int(n * 0.8)
        return slice(0, cut), slice(cut, None)
    return slice(None), slice(None)


def train_window_challenger(
    frame: pd.DataFrame, y: Any, task_type: str, seed: int = 42
) -> tuple[Any, slice, slice]:
    """Fit LightGBM on the window; returns (model, train_slice, test_slice)."""
    try:
        from lightgbm import LGBMClassifier, LGBMRegressor
    except ImportError as exc:
        raise missing_extra_error("lightgbm", "challengers") from exc

    train_sl, test_sl = temporal_split(len(frame))
    params: dict[str, Any] = {
        "n_estimators": 200,
        "learning_rate": 0.05,
        "num_leaves": 31,
        "random_state": seed,
        "verbose": -1,
    }
    model = LGBMRegressor(**params) if task_type == "regression" else LGBMClassifier(**params)
    y_series = pd.Series(y) if not isinstance(y, pd.Series) else y
    model.fit(frame.iloc[train_sl], y_series.iloc[train_sl])
    return model, train_sl, test_sl
