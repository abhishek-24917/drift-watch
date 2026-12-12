"""Known-answer tests for numerical drift (Phase 1 methodology §1)."""

import numpy as np
import pandas as pd
import pytest
from modeldriftwatch.app.services.drift.aggregate import compare_dataframes
from modeldriftwatch.app.services.drift.numerical import (
    DriftConfig,
    benjamini_hochberg,
    compute_psi,
    ks_test,
    normalized_wasserstein,
    psi_from_proportions,
)
from scipy import stats


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def test_identical_distributions_no_drift() -> None:
    rng = _rng(0)
    ref = rng.normal(0, 1, 1000)
    result = compare_dataframes(
        pd.DataFrame({"x": ref}), pd.DataFrame({"x": ref.copy()}), config=DriftConfig()
    )
    (feat,) = result.feature_results
    assert feat.statistic == pytest.approx(0.0)
    assert feat.psi == pytest.approx(0.0, abs=1e-9)
    assert feat.p_value == pytest.approx(1.0)
    assert feat.drifted is False
    assert result.dataset_drift is False


def test_hand_computed_psi() -> None:
    # (0.25-0.50)*ln(0.25/0.50) + (0.75-0.50)*ln(0.75/0.50) = 0.2746530721670274...
    expected = (0.25 - 0.5) * np.log(0.25 / 0.5) + (0.75 - 0.5) * np.log(0.75 / 0.5)
    assert psi_from_proportions(np.array([0.5, 0.5]), np.array([0.25, 0.75])) == pytest.approx(
        float(expected), abs=1e-12
    )
    assert psi_from_proportions(np.array([0.5, 0.5]), np.array([0.5, 0.5])) == pytest.approx(0.0)


def test_psi_symmetric_and_nonnegative() -> None:
    rng = _rng(1)
    for _ in range(50):
        a = rng.random(5)
        a /= a.sum()
        b = rng.random(5)
        b /= b.sum()
        assert psi_from_proportions(a, b) == pytest.approx(psi_from_proportions(b, a), abs=1e-9)
        assert psi_from_proportions(a, b) >= 0.0


def test_ks_matches_scipy() -> None:
    rng = _rng(2)
    ref, cur = rng.normal(0, 1, 800), rng.normal(0.4, 1, 800)
    stat, p_value = ks_test(ref, cur)
    expected = stats.ks_2samp(ref, cur)
    assert stat == pytest.approx(float(expected.statistic))
    assert p_value == pytest.approx(float(expected.pvalue))


def test_shifted_normal_detected() -> None:
    rng = _rng(3)
    ref = pd.DataFrame({"x": rng.normal(0, 1, 2000)})
    cur = pd.DataFrame({"x": rng.normal(1.0, 1, 2000)})
    result = compare_dataframes(ref, cur, config=DriftConfig())
    (feat,) = result.feature_results
    assert feat.drifted is True
    assert feat.psi > 0.25
    assert feat.severity == "high"
    assert result.dataset_drift is True  # 1/1 features drifted


def test_trivial_shift_significant_but_not_practically_drifted() -> None:
    """Large-n KS significance alone must not fire drift (effect-size gate)."""
    rng = _rng(4)
    ref = pd.DataFrame({"x": rng.normal(0, 1, 50_000)})
    cur = pd.DataFrame({"x": rng.normal(0.05, 1, 50_000)})
    cfg = DriftConfig(min_batch_size=200)
    result = compare_dataframes(ref, cur, config=cfg)
    (feat,) = result.feature_results
    assert feat.p_value_adjusted is not None and feat.p_value_adjusted < 0.05
    assert feat.psi < cfg.min_psi
    assert feat.effect_size < cfg.min_effect
    assert feat.drifted is False


def test_benjamini_hochberg_reference_values() -> None:
    # m=3: adj = [0.001*3/1, 0.01*3/2, 0.5*3/3], already monotone.
    adjusted = benjamini_hochberg(np.array([0.001, 0.01, 0.5]))
    assert adjusted == pytest.approx([0.003, 0.015, 0.5])
    # Unsorted input restores original order.
    adjusted = benjamini_hochberg(np.array([0.5, 0.001, 0.01]))
    assert adjusted == pytest.approx([0.5, 0.003, 0.015])
    # Monotone step-up: [0.01, 0.02, 0.9] -> raw [0.03, 0.03, 0.9].
    adjusted = benjamini_hochberg(np.array([0.01, 0.02, 0.9]))
    assert adjusted == pytest.approx([0.03, 0.03, 0.9])
    # NaN excluded from family size, stays NaN.
    adjusted = benjamini_hochberg(np.array([0.01, np.nan]))
    assert adjusted[0] == pytest.approx(0.01)
    assert np.isnan(adjusted[1])


def test_compute_psi_zero_for_identical_and_nan_safe() -> None:
    rng = _rng(5)
    ref = rng.normal(0, 1, 2000)
    assert compute_psi(ref, ref.copy()) == pytest.approx(0.0, abs=1e-9)
    with_nan = ref.copy()
    with_nan[:100] = np.nan
    assert np.isfinite(compute_psi(ref, with_nan))
    assert np.isfinite(normalized_wasserstein(ref, with_nan))


def test_wasserstein_normalized_by_reference_std() -> None:
    rng = _rng(6)
    ref = rng.normal(10, 2, 5000)
    cur = rng.normal(12, 2, 5000)  # +1 reference std
    assert normalized_wasserstein(ref, cur) == pytest.approx(1.0, abs=0.05)


def test_small_batch_low_confidence() -> None:
    rng = _rng(7)
    ref = pd.DataFrame({"x": rng.normal(0, 1, 1000)})
    cur = pd.DataFrame({"x": rng.normal(3, 1, 50)})  # huge shift, tiny batch
    result = compare_dataframes(ref, cur, config=DriftConfig(min_batch_size=200))
    assert result.low_confidence is True
    assert result.feature_results[0].low_confidence is True


def test_stationary_false_positive_rate() -> None:
    """200 stationary sims (100 here for speed): FP rate must stay near nominal α."""
    cfg = DriftConfig(min_batch_size=200)
    false_positives = 0
    trials = 100
    for seed in range(trials):
        rng = _rng(1000 + seed)
        ref = pd.DataFrame({"x": rng.normal(0, 1, 400), "y": rng.normal(5, 2, 400)})
        cur = pd.DataFrame({"x": rng.normal(0, 1, 400), "y": rng.normal(5, 2, 400)})
        result = compare_dataframes(ref, cur, config=cfg)
        false_positives += int(result.dataset_drift)
    # BH + dual gate: dataset FP should be very rare; allow generous bound.
    assert false_positives / trials < 0.05
