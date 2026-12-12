"""Before-vs-after performance comparison with bootstrap confidence intervals.

Two independent windows (baseline vs current) are resampled with replacement.
For each metric we boot the delta (current − baseline) and report the percentile
CI. The verdict uses the primary metric only (RMSE for regression, F1/macro-F1
for classification): ``degraded`` iff the CI lies entirely on the worse side of
0, ``improved`` iff entirely on the better side, else ``no_significant_change``.
Windows below ``min_labels`` labeled rows → ``insufficient_labels`` — the system
never claims degradation (or its absence) without enough labels.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from modeldriftwatch.app.services.performance.metrics import (
    LOWER_IS_BETTER,
    PRIMARY_METRIC,
    compute_metrics,
)


@dataclass(frozen=True)
class PerformanceConfig:
    min_labels: int = 30
    n_bootstrap: int = 1000
    seed: int = 42
    confidence: float = 0.95


@dataclass(frozen=True)
class WindowData:
    y_true: Any
    y_pred: Any
    y_proba: Any = None
    label: str = ""


def _metric_delta_ci(
    baseline: WindowData,
    current: WindowData,
    task_type: str,
    config: PerformanceConfig,
    rng: np.random.Generator,
) -> dict[str, dict[str, float | None]]:
    base_metrics = compute_metrics(baseline.y_true, baseline.y_pred, baseline.y_proba, task_type)
    cur_metrics = compute_metrics(current.y_true, current.y_pred, current.y_proba, task_type)
    n_base, n_cur = len(np.asarray(baseline.y_true)), len(np.asarray(current.y_true))
    alpha = 1.0 - config.confidence
    lo_q, hi_q = alpha / 2 * 100, (1 - alpha / 2) * 100

    deltas: dict[str, dict[str, float | None]] = {}
    boot: dict[str, list[float]] = {name: [] for name in base_metrics}
    for _ in range(config.n_bootstrap):
        b_idx = rng.integers(0, n_base, n_base)
        c_idx = rng.integers(0, n_cur, n_cur)

        def take(window: WindowData, idx: np.ndarray, kind: str) -> Any:
            arr = getattr(window, kind)
            return None if arr is None else np.asarray(arr)[idx]

        try:
            bm = compute_metrics(
                take(baseline, b_idx, "y_true"),
                take(baseline, b_idx, "y_pred"),
                take(baseline, b_idx, "y_proba"),
                task_type,
            )
            cm = compute_metrics(
                take(current, c_idx, "y_true"),
                take(current, c_idx, "y_pred"),
                take(current, c_idx, "y_proba"),
                task_type,
            )
        except Exception:
            continue
        for name in boot:
            if bm.get(name) is not None and cm.get(name) is not None:
                boot[name].append(float(cm[name]) - float(bm[name]))  # type: ignore[arg-type]

    for name, base_value in base_metrics.items():
        cur_value = cur_metrics.get(name)
        samples = np.asarray(boot[name], dtype=float)
        deltas[name] = {
            "baseline": base_value,
            "current": cur_value,
            "delta": (
                float(cur_value - base_value)
                if base_value is not None and cur_value is not None
                else None
            ),
            "ci_low": float(np.percentile(samples, lo_q)) if samples.size else None,
            "ci_high": float(np.percentile(samples, hi_q)) if samples.size else None,
        }
    return deltas


def compare_windows(
    baseline: WindowData,
    current: WindowData,
    task_type: str = "regression",
    config: PerformanceConfig | None = None,
) -> dict[str, Any]:
    """Compare two labeled windows; returns a JSON-ready verdict dict."""
    config = config or PerformanceConfig()
    n_base, n_cur = len(np.asarray(baseline.y_true)), len(np.asarray(current.y_true))
    primary = PRIMARY_METRIC.get(task_type, "rmse")
    result: dict[str, Any] = {
        "task_type": task_type,
        "primary_metric": primary,
        "baseline": {"label": baseline.label, "n_labeled": n_base},
        "current": {"label": current.label, "n_labeled": n_cur},
        "min_labels_required": config.min_labels,
    }
    if n_base < config.min_labels or n_cur < config.min_labels:
        result.update(
            status="insufficient_labels",
            reason=(
                f"Need ≥{config.min_labels} labeled rows per window "
                f"(baseline {n_base}, current {n_cur}). Performance change cannot be assessed."
            ),
            deltas={},
        )
        return result

    rng = np.random.default_rng(config.seed)
    deltas = _metric_delta_ci(baseline, current, task_type, config, rng)
    result["deltas"] = deltas
    primary_delta = deltas.get(primary, {})
    lo, hi = primary_delta.get("ci_low"), primary_delta.get("ci_high")
    if lo is None or hi is None:
        result.update(
            status="insufficient_labels",
            reason=f"Primary metric '{primary}' is undefined for these windows.",
        )
        return result
    worse_is_positive = primary in LOWER_IS_BETTER
    degraded = lo > 0 if worse_is_positive else hi < 0
    improved = hi < 0 if worse_is_positive else lo > 0
    if degraded:
        result.update(status="degraded", reason=f"{primary} worsened beyond its bootstrap CI.")
    elif improved:
        result.update(status="improved", reason=f"{primary} improved beyond its bootstrap CI.")
    else:
        result.update(
            status="no_significant_change", reason=f"{primary} change is within its bootstrap CI."
        )
    return result
