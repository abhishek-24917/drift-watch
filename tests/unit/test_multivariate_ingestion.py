"""Multivariate Isolation Forest + ingestion helpers (Phase 2)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.services.drift.multivariate import (
    multivariate_anomaly,
    train_isolation_forest,
)
from modeldriftwatch.app.services.ingestion import (
    IngestionError,
    compute_feature_importance,
    compute_reference_stats,
    infer_feature_schema,
    read_upload,
)


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def test_isolation_forest_anomaly_rate(tmp_path: Path) -> None:
    rng = _rng(0)
    reference = pd.DataFrame({"a": rng.normal(0, 1, 800), "b": rng.normal(0, 1, 800)})
    threshold, path = train_isolation_forest(reference, ["a", "b"], tmp_path / "if.joblib")

    stationary = pd.DataFrame({"a": rng.normal(0, 1, 400), "b": rng.normal(0, 1, 400)})
    result = multivariate_anomaly(stationary, reference, ["a", "b"], path, threshold)
    assert result.anomaly_rate < 0.05

    shifted = pd.DataFrame({"a": rng.normal(8, 1, 400), "b": rng.normal(8, 1, 400)})
    result = multivariate_anomaly(shifted, reference, ["a", "b"], path, threshold)
    assert result.anomaly_rate > 0.5
    assert result.binomial_p_value < 0.001
    assert result.top_features  # attribution present


def test_infer_schema_and_stats() -> None:
    frame = pd.DataFrame(
        {
            "row_key": ["a", "b"],
            "temperature": [1.0, 2.0],
            "region": ["N", "S"],
            "prediction": [0.5, 0.6],
            "target": [0.4, 0.7],
        }
    )
    schema = infer_feature_schema(frame)
    assert schema == {
        "row_key": "id",
        "temperature": "numerical",
        "region": "categorical",
        "prediction": "prediction",
        "target": "target",
    }
    stats = compute_reference_stats(frame, schema)
    assert stats["temperature"]["bin_edges"] is not None
    assert stats["region"]["category_frequencies"] == pytest.approx({"N": 0.5, "S": 0.5})


def test_importance_equal_without_target() -> None:
    frame = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [4.0, 5.0, 6.0]})
    result = compute_feature_importance(frame, {"x": "numerical", "y": "numerical"})
    assert result.method.startswith("equal")
    assert result.weights == pytest.approx({"x": 0.5, "y": 0.5})


def test_read_upload_rejections() -> None:
    settings = Settings()
    with pytest.raises(IngestionError, match="empty"):
        read_upload(b"", "x.csv", settings)
    with pytest.raises(IngestionError, match="Unsupported"):
        read_upload(b"a,b\n1,2", "x.txt", settings)
    with pytest.raises(IngestionError, match="no rows|Could not parse"):
        read_upload(b"a,b\n", "x.csv", settings)
