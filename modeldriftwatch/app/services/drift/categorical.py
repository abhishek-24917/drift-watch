"""Categorical drift statistics (docs/methodology.md §2).

- Chi-square test of homogeneity on the 2×k (reference/current × category) table,
  after merging rare reference categories (share < ``rare_category_max_share``) and
  unseen current categories into ``__other__``.
- PSI over category proportions (same ε-smoothed definition as numerical).
- Effect size: Cramér's V = sqrt(χ² / n) for the 2×k table (V ∈ [0, 1]).
- Unseen-category rate: share of non-missing current rows whose category never
  appears in the reference. Missing values are dropped here; missing-rate
  changes are quality findings (quality.py), not categorical drift.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from modeldriftwatch.app.services.drift.numerical import DriftConfig, psi_from_proportions

OTHER = "__other__"


@dataclass(frozen=True)
class CategoricalStats:
    statistic: float
    p_value: float
    psi: float
    effect_size: float
    unseen_category_rate: float
    n_categories: int


def _clean(values: pd.Series) -> pd.Series:
    return values.dropna()


def categorical_stats(
    reference: pd.Series,
    current: pd.Series,
    config: DriftConfig,
) -> CategoricalStats:
    ref = _clean(reference)
    cur = _clean(current)
    if ref.empty or cur.empty:
        return CategoricalStats(float("nan"), float("nan"), float("nan"), float("nan"), 0.0, 0)

    ref_counts = ref.value_counts()
    rare = set(
        ref_counts[ref_counts / ref_counts.sum() < config.rare_category_max_share].index.tolist()
    )

    def _merge(s: pd.Series) -> pd.Series:
        return s.where(~s.isin(rare), OTHER)

    ref_m = _merge(ref)
    cur_m = cur.where(cur.isin(set(ref_counts.index.tolist())), OTHER)
    cur_m = cur_m.where(~cur_m.isin(rare), OTHER)

    categories = sorted(set(ref_m.unique().tolist()) | set(cur_m.unique().tolist()), key=str)
    ref_table = ref_m.value_counts().reindex(categories, fill_value=0).to_numpy(dtype=float)
    cur_table = cur_m.value_counts().reindex(categories, fill_value=0).to_numpy(dtype=float)

    table = np.vstack([ref_table, cur_table])
    # Drop structural-zero columns (can occur only via merge edge cases).
    table = table[:, table.sum(axis=0) > 0]
    if table.shape[1] < 2:
        statistic, p_value, effect = 0.0, 1.0, 0.0
    else:
        chi2, p_value_, _, _ = stats.chi2_contingency(table, correction=False)
        statistic, p_value = float(chi2), float(p_value_)
        effect = float(np.sqrt(chi2 / table.sum())) if table.sum() > 0 else 0.0

    unseen_rate = float((~cur.isin(set(ref_counts.index.tolist()))).mean()) if len(cur) else 0.0
    return CategoricalStats(
        statistic=statistic,
        p_value=p_value,
        psi=psi_from_proportions(ref_table, cur_table),
        effect_size=effect,
        unseen_category_rate=unseen_rate,
        n_categories=int(table.shape[1]),
    )
