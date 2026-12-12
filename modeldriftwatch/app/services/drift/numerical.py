"""Numerical drift statistics — owned implementation (NumPy/SciPy only).

Definitions (see docs/methodology.md §1):

- **Kolmogorov–Smirnov (two-sample):** ``scipy.stats.ks_2samp`` statistic D and p-value.
  Sensitive to *any* distributional difference; with large n it flags trivial shifts,
  which is why the practical-effect gate below exists.
- **Population Stability Index (PSI):** bins are quantile bins of the *reference*
  (first/last open-ended). PSI = Σ (cur% − ref%) · ln(cur% / ref%), with ε=1e-4
  smoothing on empty bins. <0.1 none, 0.1–0.25 moderate, >0.25 high (configurable).
- **Effect size:** Wasserstein-1 distance normalized by reference std. Complements
  PSI: a pure location shift of 0.05σ is statistically detectable at large n but
  practically meaningless, and must not be called drift.

A feature is ``drifted`` only if BOTH gates pass (enforced in aggregate.py):
significant after Benjamini–Hochberg correction AND (PSI ≥ min_psi OR effect ≥ min_effect).
"""

from dataclasses import dataclass, field
from typing import cast

import numpy as np
from numpy.typing import NDArray
from scipy import stats

EPS = 1e-4

Vector = NDArray[np.float64]


@dataclass(frozen=True)
class DriftConfig:
    """Thresholds for drift decisions (recorded in drift_runs.config_snapshot)."""

    alpha: float = 0.05
    min_psi: float = 0.1
    min_effect: float = 0.2
    n_bins: int = 10
    min_batch_size: int = 200
    psi_moderate: float = 0.1
    psi_high: float = 0.25
    dataset_drift_share: float = 0.5
    rare_category_max_share: float = 0.01
    missing_rate_delta: float = 0.05
    out_of_range_share_threshold: float = 0.05


def _finite(values: Vector) -> Vector:
    arr = np.asarray(values, dtype=float).ravel()
    return cast(Vector, arr[np.isfinite(arr)])


def ks_test(reference: Vector, current: Vector) -> tuple[float, float]:
    """Two-sample Kolmogorov–Smirnov test. Returns (statistic, p_value); NaN if either side empty."""
    ref, cur = _finite(reference), _finite(current)
    if ref.size == 0 or cur.size == 0:
        return (float("nan"), float("nan"))
    result = stats.ks_2samp(ref, cur)
    return (float(result.statistic), float(result.pvalue))


def quantile_bin_edges(reference: Vector, n_bins: int = 10) -> Vector:
    """Inner quantile edges of the reference (deduplicated).

    Outer edges are open-ended (±inf) at PSI time, so values outside the
    reference range fall into the first/last bins rather than being dropped.
    A constant reference yields <2 edges, signalling the degenerate case.
    """
    ref = _finite(reference)
    if ref.size == 0 or n_bins < 2:
        return np.empty(0, dtype=float)
    quantiles = np.linspace(0.0, 1.0, n_bins + 1)[1:-1]
    edges = np.unique(np.quantile(ref, quantiles))
    return edges.astype(float)


def _smoothed_proportions(counts: Vector) -> Vector:
    counts = np.asarray(counts, dtype=float)
    total = counts.sum()
    if total <= 0:
        return np.full(counts.shape, 1.0 / counts.size) if counts.size else counts
    props = counts / total
    props = np.where(props <= 0, EPS, props)
    result: Vector = props / props.sum()
    return result


def psi_from_proportions(reference_props: Vector, current_props: Vector) -> float:
    """PSI = Σ (cur% − ref%) · ln(cur% / ref%) over aligned proportions (ε-smoothed)."""
    ref = _smoothed_proportions(np.asarray(reference_props, dtype=float))
    cur = _smoothed_proportions(np.asarray(current_props, dtype=float))
    if ref.shape != cur.shape:
        raise ValueError("reference and current proportions must have the same shape")
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def _bin_proportions(values: Vector, inner_edges: Vector) -> Vector:
    edges = np.concatenate(([-np.inf], inner_edges, [np.inf]))
    counts, _ = np.histogram(_finite(values), bins=edges)
    return _smoothed_proportions(counts.astype(float))


def compute_psi(
    reference: Vector,
    current: Vector,
    n_bins: int = 10,
    bin_edges: Vector | None = None,
) -> float:
    """PSI of current vs reference using reference-quantile bins (cached edges reusable).

    Degenerate constant reference: PSI is 0.0 when current is the same constant,
    otherwise the share of current mass outside that single value drives one bin
    to 1.0 vs 0.0 — reported as a large PSI via the two-bin fallback below.
    """
    edges = (
        quantile_bin_edges(reference, n_bins)
        if bin_edges is None
        else np.asarray(bin_edges, dtype=float)
    )
    if edges.size == 0:
        ref = _finite(reference)
        cur = _finite(current)
        if ref.size == 0 or cur.size == 0:
            return float("nan")
        return 0.0 if np.all(cur == ref[0]) else 1.0
    return psi_from_proportions(
        _bin_proportions(reference, edges), _bin_proportions(current, edges)
    )


def normalized_wasserstein(reference: Vector, current: Vector) -> float:
    """Wasserstein-1 distance / std(reference). 0.0 = identical; 1.0 = one reference-σ shift."""
    ref, cur = _finite(reference), _finite(current)
    if ref.size == 0 or cur.size == 0:
        return float("nan")
    distance = float(stats.wasserstein_distance(ref, cur))
    ref_std = float(np.std(ref, ddof=1)) if ref.size > 1 else 0.0
    if ref_std <= 0:
        return 0.0 if distance == 0.0 else 1.0  # documented sentinel for constant reference
    return distance / ref_std


def benjamini_hochberg(p_values: Vector) -> Vector:
    """Benjamini–Hochberg adjusted p-values (FDR step-up; monotonic, clipped to [0, 1]).

    NaN inputs are excluded from the family size m and remain NaN.
    Reference: Benjamini & Hochberg (1995), JRSS-B 57(1):289-300.
    """
    p = np.asarray(p_values, dtype=float).ravel()
    adjusted = np.full(p.shape, np.nan)
    valid = np.isfinite(p)
    if not np.any(valid):
        return adjusted
    p_valid = p[valid]
    m = p_valid.size
    order = np.argsort(p_valid)
    ranked = p_valid[order]
    raw_adj = ranked * m / (np.arange(1, m + 1))
    # Enforce monotonicity from the largest p-value downwards.
    adj_sorted = np.minimum.accumulate(raw_adj[::-1])[::-1]
    adj_sorted = np.clip(adj_sorted, 0.0, 1.0)
    restored = np.empty(m, dtype=float)
    restored[order] = adj_sorted
    adjusted[valid] = restored
    return adjusted


def severity_from_psi(psi: float, config: DriftConfig) -> str:
    if not np.isfinite(psi):
        return "none"
    if psi >= config.psi_high:
        return "high"
    if psi >= config.psi_moderate:
        return "moderate"
    return "none"


@dataclass
class FeatureDriftResult:
    """Per-feature drift outcome (one row of feature_drift_results in Phase 2)."""

    feature: str
    test: str  # "ks" | "chi2"
    statistic: float
    p_value: float
    psi: float
    effect_size: float
    p_value_adjusted: float | None = None
    drifted: bool = False
    severity: str = "none"
    importance_weight: float = 0.0
    low_confidence: bool = False
    unseen_category_rate: float | None = None
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class NumericalStats:
    """Raw (pre-correction) numerical drift statistics for one feature."""

    statistic: float
    p_value: float
    psi: float
    effect_size: float


def numerical_stats(
    reference: Vector,
    current: Vector,
    config: DriftConfig,
    bin_edges: Vector | None = None,
) -> NumericalStats:
    statistic, p_value = ks_test(reference, current)
    return NumericalStats(
        statistic=statistic,
        p_value=p_value,
        psi=compute_psi(reference, current, config.n_bins, bin_edges),
        effect_size=normalized_wasserstein(reference, current),
    )
