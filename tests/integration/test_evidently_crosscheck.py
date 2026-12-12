"""Evidently cross-check: our KS p-values agree with evidently 0.7.23 within tolerance.

Uses the verified DataDriftPreset API via app/adapters/evidently_adapter.py only.
"""

import numpy as np
import pandas as pd
import pytest
from modeldriftwatch.app.adapters.evidently_adapter import cross_check_ks_pvalues
from modeldriftwatch.app.services.drift.numerical import ks_test


@pytest.mark.slow
def test_ks_pvalues_agree_with_evidently() -> None:
    rng = np.random.default_rng(42)
    reference = pd.DataFrame({"x": rng.normal(0, 1, 600), "y": rng.normal(5, 2, 600)})
    current = pd.DataFrame({"x": rng.normal(0.8, 1, 600), "y": rng.normal(5, 2, 600)})

    evidently_p = cross_check_ks_pvalues(reference, current, columns=["x", "y"])
    assert set(evidently_p) == {"x", "y"}
    for col in ("x", "y"):
        _, ours = ks_test(reference[col].to_numpy(dtype=float), current[col].to_numpy(dtype=float))
        assert evidently_p[col] == pytest.approx(ours, rel=1e-3, abs=1e-9)
    # Sanity: x shifted (tiny p), y stationary (non-significant-ish).
    assert evidently_p["x"] < 1e-6
    assert evidently_p["y"] > 0.001
