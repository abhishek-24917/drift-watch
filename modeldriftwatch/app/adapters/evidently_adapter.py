"""Evidently adapter — cross-check/report rendering only (never the sole implementation).

Verified against the installed evidently 0.7.23 API (2026-12-09):
``evidently.Report([evidently.presets.DataDriftPreset()]).run(current, reference)``
returns a Snapshot (current FIRST — opposite the legacy order);
``snapshot.dict()["metrics"]`` contains one ``ValueDrift(column=…, method="K-S p_value")``
entry per column whose ``value`` is the two-sample KS p-value, and
``DriftedColumnsCount`` for the dataset-level share. Inspect before reuse if
the pin changes; this module is the only place allowed to import evidently.
"""

import warnings
from typing import Any

import pandas as pd

from modeldriftwatch.app.optional import missing_extra_error


def cross_check_ks_pvalues(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    columns: list[str] | None = None,
) -> dict[str, float]:
    """Evidently DataDriftPreset KS p-value per column (for agreement tests/reports)."""
    # evidently 0.7.23 (and its litestar transitive) emit import-time
    # DeprecationWarnings (np.core alias, litestar Dependency) under NumPy 2.x /
    # recent litestar; the API works, but pytest's error::DeprecationWarning
    # would turn them into failures. Suppress deprecations scoped to this call only.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            from evidently import Report
            from evidently.presets import DataDriftPreset
        except ImportError as exc:
            raise missing_extra_error("evidently", "reports") from exc

        report = Report([DataDriftPreset(columns=columns)])
        snapshot = report.run(current, reference)  # verified order: current, reference
        payload: dict[str, Any] = snapshot.dict()
    pvalues: dict[str, float] = {}
    for metric in payload.get("metrics", []):
        config = metric.get("config", {}) if isinstance(metric, dict) else {}
        column = config.get("column")
        if column is not None and isinstance(metric.get("value"), (int, float)):
            pvalues[str(column)] = float(metric["value"])
    return pvalues


def cross_check_drift(*args: Any, **kwargs: Any) -> Any:
    """Backward-compatible entry point: same as cross_check_ks_pvalues."""
    return cross_check_ks_pvalues(*args, **kwargs)
