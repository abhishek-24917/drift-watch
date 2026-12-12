"""Dataset-level drift comparison (docs/methodology.md §1–§3, §5).

Pipeline: per-feature statistics → Benjamini–Hochberg across features →
dual-gate drift decision (significant AND practically meaningful) →
dataset-level rule (drifted-share ≥ ``dataset_drift_share``, default 0.5).

Sample-size safeguard: batches smaller than ``min_batch_size`` rows are flagged
``low_confidence``; callers (recommendation engine, Phase 6) must not raise
CRITICAL alerts from them.

Feature roles: ``"numerical"`` | ``"categorical"``. When not supplied, roles are
inferred from pandas dtypes (numeric → numerical, everything else categorical).
Target/prediction columns are excluded by the caller via ``feature_roles``
(e.g. Phase 2 schema marks them separately; prediction drift is compared in
its own run so the four signals stay separate).
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from modeldriftwatch.app.services.drift.categorical import categorical_stats
from modeldriftwatch.app.services.drift.numerical import (
    DriftConfig,
    FeatureDriftResult,
    benjamini_hochberg,
    numerical_stats,
    severity_from_psi,
)
from modeldriftwatch.app.services.drift.quality import QualityFinding, quality_checks

FeatureRoles = dict[str, str]


@dataclass(frozen=True)
class DatasetDriftResult:
    dataset_drift: bool
    drifted_feature_share: float
    importance_weighted_drift_share: float
    feature_results: list[FeatureDriftResult]
    quality_findings: list[QualityFinding] = field(default_factory=list)
    low_confidence: bool = False
    n_features: int = 0
    n_drifted: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "dataset_drift": self.dataset_drift,
            "drifted_feature_share": self.drifted_feature_share,
            "importance_weighted_drift_share": self.importance_weighted_drift_share,
            "low_confidence": self.low_confidence,
            "n_features": self.n_features,
            "n_drifted": self.n_drifted,
            "features": [
                {
                    "feature": r.feature,
                    "test": r.test,
                    "statistic": r.statistic,
                    "p_value": r.p_value,
                    "p_value_adjusted": r.p_value_adjusted,
                    "psi": r.psi,
                    "effect_size": r.effect_size,
                    "drifted": r.drifted,
                    "severity": r.severity,
                    "importance_weight": r.importance_weight,
                    "low_confidence": r.low_confidence,
                    "unseen_category_rate": r.unseen_category_rate,
                }
                for r in self.feature_results
            ],
            "quality_findings": [
                {
                    "check": f.check,
                    "feature": f.feature,
                    "severity": f.severity,
                    "message": f.message,
                    "details": f.details,
                }
                for f in self.quality_findings
            ],
        }


def infer_feature_roles(frame: pd.DataFrame) -> FeatureRoles:
    """Numeric dtypes → numerical; everything else → categorical."""
    roles: FeatureRoles = {}
    for col in frame.columns:
        roles[str(col)] = (
            "numerical" if pd.api.types.is_numeric_dtype(frame[col]) else "categorical"
        )
    return roles


def _severity(result: FeatureDriftResult, config: DriftConfig) -> str:
    if result.drifted:
        if result.psi >= config.psi_high or result.effect_size >= 0.5:
            return "high"
        if result.psi >= config.psi_moderate:
            return "moderate"
        return "low"  # effect-size-only drift
    # Not drifted: a meaningful-magnitude but insignificant shift is worth a low flag.
    if severity_from_psi(result.psi, config) != "none" or result.effect_size >= config.min_effect:
        return "low"
    return "none"


def _is_drifted(result: FeatureDriftResult, config: DriftConfig) -> bool:
    p_adj = result.p_value_adjusted if result.p_value_adjusted is not None else result.p_value
    if not np.isfinite(p_adj) or p_adj >= config.alpha:
        return False
    return result.psi >= config.min_psi or result.effect_size >= config.min_effect


def compare_dataframes(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    feature_roles: FeatureRoles | None = None,
    config: DriftConfig | None = None,
    feature_importance: dict[str, float] | None = None,
) -> DatasetDriftResult:
    """Compare a current batch against the reference, per feature and overall."""
    config = config or DriftConfig()
    roles = feature_roles or infer_feature_roles(reference)
    low_confidence = len(current) < config.min_batch_size

    results: list[FeatureDriftResult] = []
    for feature, role in roles.items():
        if feature not in reference.columns or feature not in current.columns:
            continue
        weight = float((feature_importance or {}).get(feature, 0.0))
        if role == "numerical":
            ns = numerical_stats(
                reference[feature].to_numpy(dtype=float, na_value=np.nan),
                current[feature].to_numpy(dtype=float, na_value=np.nan),
                config,
            )
            results.append(
                FeatureDriftResult(
                    feature=feature,
                    test="ks",
                    statistic=ns.statistic,
                    p_value=ns.p_value,
                    psi=ns.psi,
                    effect_size=ns.effect_size,
                    importance_weight=weight,
                    low_confidence=low_confidence,
                )
            )
        else:
            cs = categorical_stats(reference[feature], current[feature], config)
            results.append(
                FeatureDriftResult(
                    feature=feature,
                    test="chi2",
                    statistic=cs.statistic,
                    p_value=cs.p_value,
                    psi=cs.psi,
                    effect_size=cs.effect_size,
                    importance_weight=weight,
                    low_confidence=low_confidence,
                    unseen_category_rate=cs.unseen_category_rate,
                    details={"n_categories": cs.n_categories},
                )
            )

    adjusted = benjamini_hochberg(np.array([r.p_value for r in results], dtype=float))
    for result, p_adj in zip(results, adjusted, strict=True):
        result.p_value_adjusted = float(p_adj) if np.isfinite(p_adj) else None
        result.drifted = _is_drifted(result, config)
        result.severity = _severity(result, config)

    n_features = len(results)
    n_drifted = sum(1 for r in results if r.drifted)
    share = (n_drifted / n_features) if n_features else 0.0

    total_importance = sum(r.importance_weight for r in results)
    if total_importance > 0:
        weighted_share = sum(r.importance_weight for r in results if r.drifted) / total_importance
    else:
        weighted_share = share

    return DatasetDriftResult(
        dataset_drift=bool(n_features and share >= config.dataset_drift_share),
        drifted_feature_share=float(share),
        importance_weighted_drift_share=float(weighted_share),
        feature_results=results,
        quality_findings=quality_checks(
            reference,
            current,
            config,
            excluded_columns=frozenset(
                (set(reference.columns) | set(current.columns)) - set(roles)
            ),
        ),
        low_confidence=low_confidence,
        n_features=n_features,
        n_drifted=n_drifted,
    )
