"""Performance metrics + bootstrap before/after comparison (Phase 3)."""

import numpy as np
import pytest
from modeldriftwatch.app.services.performance.comparison import (
    PerformanceConfig,
    WindowData,
    compare_windows,
)
from modeldriftwatch.app.services.performance.metrics import compute_metrics


def test_regression_metrics_known_values() -> None:
    m = compute_metrics([2.0, 4.0], [1.0, 4.0], task_type="regression")
    assert m["mae"] == pytest.approx(0.5)
    assert m["rmse"] == pytest.approx(float(np.sqrt(0.5)))
    assert m["mape"] == pytest.approx(((1 / 2) + 0) / 2 * 100)


def test_binary_metrics_and_undefined_auc() -> None:
    y_true = [0, 0, 1, 1]
    y_pred = [0, 0, 1, 1]
    y_proba = np.array([[0.9, 0.1], [0.8, 0.2], [0.3, 0.7], [0.1, 0.9]])
    m = compute_metrics(y_true, y_pred, y_proba, task_type="binary")
    assert m["accuracy"] == 1.0
    assert m["f1"] == 1.0
    assert m["roc_auc"] == 1.0
    assert m["log_loss"] is not None and m["log_loss"] < 0.5

    # Single true class: ROC-AUC undefined -> None, never a crash or a fake 0.
    single = compute_metrics([1, 1, 1], [1, 1, 0], task_type="binary")
    assert single["roc_auc"] is None


def test_multiclass_macro_f1() -> None:
    m = compute_metrics([0, 1, 2, 2], [0, 1, 1, 2], task_type="multiclass")
    assert m["accuracy"] == pytest.approx(0.75)
    assert m["macro_f1"] is not None and 0 < m["macro_f1"] <= 1.0


def _window(rng: np.random.Generator, n: int, error_sd: float, label: str) -> WindowData:
    y_true = rng.normal(0, 1, n)
    return WindowData(y_true, y_true + rng.normal(0, error_sd, n), label=label)


def test_comparison_detects_degradation() -> None:
    rng = np.random.default_rng(0)
    baseline = _window(rng, 500, 0.1, "baseline")
    current = _window(rng, 500, 1.0, "current")  # error sd 10x worse
    result = compare_windows(
        baseline, current, task_type="regression", config=PerformanceConfig(n_bootstrap=300)
    )
    assert result["status"] == "degraded"
    assert result["deltas"]["rmse"]["ci_low"] > 0


def test_comparison_identical_windows_no_significant_change() -> None:
    rng = np.random.default_rng(1)
    y_true = rng.normal(0, 1, 400)
    y_pred = y_true + rng.normal(0, 0.5, 400)
    baseline = WindowData(y_true.copy(), y_pred.copy(), label="baseline")
    current = WindowData(y_true.copy(), y_pred.copy(), label="current")
    result = compare_windows(
        baseline, current, task_type="regression", config=PerformanceConfig(n_bootstrap=300)
    )
    assert result["status"] == "no_significant_change"


def test_comparison_insufficient_labels() -> None:
    rng = np.random.default_rng(2)
    baseline = _window(rng, 500, 0.1, "baseline")
    current = _window(rng, 5, 1.0, "current")
    result = compare_windows(
        baseline, current, task_type="regression", config=PerformanceConfig(n_bootstrap=50)
    )
    assert result["status"] == "insufficient_labels"
    assert "cannot be assessed" in result["reason"]


def test_binary_metrics_accept_string_labels() -> None:
    # Regression (Elec2 case study): CSV-submitted 0/1 labels are strings and
    # sklearn's pos_label=1 raised ValueError before normalization.
    from modeldriftwatch.app.services.performance.metrics import compute_metrics

    metrics = compute_metrics(
        ["0", "1", "1", "0", "1"],
        ["0", "1", "0", "0", "1"],
        task_type="binary",
    )
    assert metrics["accuracy"] == pytest.approx(0.8)
    assert metrics["f1"] is not None


def test_multiclass_metrics_accept_object_dtype_int_labels() -> None:
    # Regression (INSECTS case study): parquet-read integer labels arrive as
    # object dtype and sklearn rejected them as "unknown" targets.
    metrics = compute_metrics(
        np.array([2, 3, 3, 11], dtype=object),
        np.array([2, 3, 2, 11], dtype=object),
        task_type="multiclass",
    )
    assert metrics["accuracy"] == pytest.approx(0.75)
    assert metrics["macro_f1"] is not None
