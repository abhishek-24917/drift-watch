"""Multivariate anomaly detection (docs/methodology.md §4).

An ``IsolationForest`` is trained once per reference dataset on its numeric
features (median-imputed) and persisted under the storage volume. A batch's
anomaly rate is the share of rows scoring below the 1st percentile of
*reference* scores; under no change the expected rate is 1%, assessed with a
one-sided binomial test. Attribution for anomalous rows uses per-feature
|z-score| vs the reference mean/std (a deliberately simple, explainable proxy —
not a Shapley value).

Persistence uses joblib on server-generated paths only, loaded by this module;
the public demo never accepts model-file uploads (``ALLOW_MODEL_UPLOAD``), so
these artifacts are always produced by ModelDriftWatch itself.
"""

from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import IsolationForest

RANDOM_STATE = 42
EXPECTED_ANOMALY_RATE = 0.01


@dataclass(frozen=True)
class MultivariateResult:
    anomaly_rate: float
    n_anomalous: int
    n_rows: int
    binomial_p_value: float
    threshold: float
    top_features: list[dict[str, object]]


def _matrix(frame: pd.DataFrame, features: list[str]) -> np.ndarray:
    sub = frame[features].apply(pd.to_numeric, errors="coerce")
    return np.asarray(sub.to_numpy(dtype=float), dtype=float)


def train_isolation_forest(
    reference: pd.DataFrame, features: list[str], storage_path: Path
) -> tuple[float, str]:
    """Fit on reference numerics; persist; return (1st-pctile score threshold, path).

    Training uses a deterministic ≤20k-row subsample on large references (the
    threshold is the 1st percentile of *training-subsample* reference scores);
    scoring always uses the full batch.
    """
    matrix = _matrix(reference, features)
    if matrix.shape[0] > 20_000:
        rng = np.random.default_rng(RANDOM_STATE)
        idx = np.sort(rng.choice(matrix.shape[0], size=20_000, replace=False))
        matrix = matrix[idx]
    medians = np.nanmedian(matrix, axis=0)
    filled = np.where(np.isfinite(matrix), matrix, medians)
    model = IsolationForest(n_estimators=100, random_state=RANDOM_STATE)
    model.fit(filled)
    scores = model.score_samples(filled)
    threshold = float(np.quantile(scores, EXPECTED_ANOMALY_RATE))
    storage_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, storage_path)
    return threshold, str(storage_path)


def multivariate_anomaly(
    current: pd.DataFrame,
    reference: pd.DataFrame,
    features: list[str],
    model_path: str,
    threshold: float,
) -> MultivariateResult:
    """Score a batch against the persisted reference forest."""
    model: IsolationForest = joblib.load(model_path)
    cur = _matrix(current, features)
    ref = _matrix(reference, features)
    medians = np.nanmedian(ref, axis=0)
    cur_filled = np.where(np.isfinite(cur), cur, medians)
    scores = model.score_samples(cur_filled)
    anomalous = scores < threshold
    n_rows = int(cur.shape[0])
    n_anomalous = int(anomalous.sum())
    if n_rows:
        binom = stats.binomtest(n_anomalous, n_rows, EXPECTED_ANOMALY_RATE, alternative="greater")
        p_value = float(binom.pvalue)
    else:
        p_value = float("nan")

    top_features: list[dict[str, object]] = []
    if n_anomalous:
        ref_mean = np.nanmean(ref, axis=0)
        ref_std = np.nanstd(ref, axis=0)
        ref_std = np.where(ref_std > 0, ref_std, 1.0)
        z = np.abs((cur_filled[anomalous] - ref_mean) / ref_std)
        mean_z = z.mean(axis=0)
        order = np.argsort(mean_z)[::-1][:5]
        top_features = [
            {"feature": features[int(i)], "mean_abs_z_anomalous": float(mean_z[int(i)])}
            for i in order
        ]
    return MultivariateResult(
        anomaly_rate=(n_anomalous / n_rows) if n_rows else 0.0,
        n_anomalous=n_anomalous,
        n_rows=n_rows,
        binomial_p_value=p_value,
        threshold=threshold,
        top_features=top_features,
    )
