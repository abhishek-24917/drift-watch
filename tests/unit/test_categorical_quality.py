"""Categorical drift + data-quality checks (Phase 1 methodology §2–§3)."""

import numpy as np
import pandas as pd
import pytest
from modeldriftwatch.app.services.drift.aggregate import compare_dataframes
from modeldriftwatch.app.services.drift.categorical import categorical_stats
from modeldriftwatch.app.services.drift.numerical import DriftConfig
from modeldriftwatch.app.services.drift.quality import quality_checks


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def test_categorical_identical_no_drift() -> None:
    rng = _rng(0)
    cats = rng.choice(["a", "b", "c"], 2000, p=[0.5, 0.3, 0.2])
    result = compare_dataframes(
        pd.DataFrame({"c": cats}), pd.DataFrame({"c": cats.copy()}), config=DriftConfig()
    )
    (feat,) = result.feature_results
    assert feat.psi == pytest.approx(0.0, abs=1e-9)
    assert feat.drifted is False
    assert feat.test == "chi2"


def test_categorical_shift_and_unseen_categories() -> None:
    rng = _rng(1)
    ref = pd.Series(rng.choice(["a", "b"], 3000, p=[0.9, 0.1]))
    cur = pd.Series(rng.choice(["a", "b", "zz_new"], 3000, p=[0.4, 0.4, 0.2]))
    stats = categorical_stats(ref, cur, DriftConfig())
    assert stats.unseen_category_rate == pytest.approx(0.2, abs=0.02)
    result = compare_dataframes(
        pd.DataFrame({"c": ref}), pd.DataFrame({"c": cur}), config=DriftConfig()
    )
    (feat,) = result.feature_results
    assert feat.drifted is True
    assert feat.p_value < 0.001


def test_quality_missing_spike_and_schema() -> None:
    rng = _rng(2)
    ref = pd.DataFrame({"x": rng.normal(0, 1, 1000), "y": rng.normal(0, 1, 1000)})
    cur = pd.DataFrame({"x": rng.normal(0, 1, 1000), "extra": rng.normal(0, 1, 1000)})
    cur.loc[:299, "x"] = np.nan  # 30% missing spike
    findings = quality_checks(ref, cur, DriftConfig())
    checks = {f.check for f in findings}
    assert "schema_missing_columns" in checks
    assert "schema_extra_columns" in checks
    assert "missing_rate_change" in checks


def test_quality_unit_change_out_of_range() -> None:
    """°C→°F must surface as quality/drift evidence, never silently pass."""
    rng = _rng(3)
    ref = pd.DataFrame({"temp_c": rng.uniform(0, 30, 2000)})
    cur = ref.copy()
    cur["temp_c"] = cur["temp_c"] * 1.8 + 32  # unit change
    findings = quality_checks(ref, cur, DriftConfig())
    assert any(f.check == "out_of_range_share" and f.feature == "temp_c" for f in findings)
    result = compare_dataframes(ref, cur, config=DriftConfig())
    assert result.feature_results[0].drifted is True


def test_quality_constant_and_duplicates() -> None:
    rng = _rng(4)
    ref = pd.DataFrame({"x": rng.normal(0, 1, 1000)})
    cur = pd.DataFrame({"x": np.full(1000, 3.14)})
    findings = quality_checks(ref, cur, DriftConfig())
    assert any(f.check == "constant_column" for f in findings)

    dup_heavy = pd.DataFrame({"x": np.concatenate([rng.normal(0, 1, 10), np.full(990, 1.0)])})
    findings = quality_checks(ref, dup_heavy, DriftConfig())
    assert any(f.check == "duplicate_rate_change" for f in findings)


def test_aggregate_importance_weighted_share() -> None:
    rng = _rng(5)
    ref = pd.DataFrame({"hot": rng.normal(0, 1, 2000), "cold": rng.normal(0, 1, 2000)})
    cur = pd.DataFrame({"hot": rng.normal(2, 1, 2000), "cold": rng.normal(0, 1, 2000)})
    result = compare_dataframes(
        ref, cur, config=DriftConfig(), feature_importance={"hot": 0.9, "cold": 0.1}
    )
    by_feature = {r.feature: r for r in result.feature_results}
    assert by_feature["hot"].drifted is True
    assert by_feature["cold"].drifted is False
    assert result.drifted_feature_share == pytest.approx(0.5)
    assert result.importance_weighted_drift_share == pytest.approx(0.9, abs=0.05)
    payload = result.to_dict()
    assert payload["n_drifted"] == 1
    assert payload["features"][0]["severity"] in {"none", "low", "moderate", "high"}


def test_quality_checks_exclude_non_feature_columns() -> None:
    # Issue #10: a scored batch has no target column yet and row_key values
    # legitimately leave the reference envelope; neither is a pipeline break.
    rng = _rng(9)
    ref = pd.DataFrame(
        {
            "row_key": range(500),
            "x": rng.normal(0, 1, 500),
            "target": rng.normal(0, 1, 500),
            "prediction": rng.normal(0, 1, 500),
        }
    )
    cur = pd.DataFrame(
        {
            "row_key": range(500, 1000),
            "x": rng.normal(0, 1, 500),
            "prediction": rng.normal(0, 1, 500),
        }
    )
    findings = quality_checks(
        ref, cur, DriftConfig(), excluded_columns=frozenset({"row_key", "target", "prediction"})
    )
    assert not any(f.check == "schema_missing_columns" for f in findings)
    assert not any(f.feature == "row_key" for f in findings)

    # Via compare_dataframes with explicit feature roles (the API path):
    result = compare_dataframes(ref, cur, feature_roles={"x": "numerical"}, config=DriftConfig())
    assert not any(f.check == "schema_missing_columns" for f in result.quality_findings)
