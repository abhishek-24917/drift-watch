"""Batch analysis orchestration: data drift + prediction drift + multivariate.

Pure service (no DB/FastAPI): routers load dataframes, call this, persist.
The four signals stay separate in the returned structure.
"""

from dataclasses import dataclass

import pandas as pd

from modeldriftwatch.app.services.drift.aggregate import DatasetDriftResult, compare_dataframes
from modeldriftwatch.app.services.drift.multivariate import MultivariateResult, multivariate_anomaly
from modeldriftwatch.app.services.drift.numerical import DriftConfig
from modeldriftwatch.app.services.ingestion import features_of_role


@dataclass(frozen=True)
class BatchAnalysis:
    data_drift: DatasetDriftResult
    prediction_drift: dict[str, object] | None
    multivariate: MultivariateResult | None


def run_batch_analysis(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    schema: dict[str, str],
    importance_weights: dict[str, float],
    config: DriftConfig,
    isolation_forest_path: str | None,
    anomaly_threshold: float | None,
) -> BatchAnalysis:
    feature_roles = {
        col: schema[col]
        for col in features_of_role(schema, "numerical") + features_of_role(schema, "categorical")
        if col in reference.columns and col in current.columns
    }
    data_drift = compare_dataframes(
        reference,
        current,
        feature_roles=feature_roles,
        config=config,
        feature_importance=importance_weights,
    )

    prediction_drift: dict[str, object] | None = None
    for col in features_of_role(schema, "prediction"):
        if col in reference.columns and col in current.columns:
            is_num = pd.api.types.is_numeric_dtype(
                reference[col]
            ) and pd.api.types.is_numeric_dtype(current[col])
            pred_result = compare_dataframes(
                reference[[col]],
                current[[col]],
                feature_roles={col: "numerical" if is_num else "categorical"},
                config=config,
            )
            prediction_drift = pred_result.to_dict()
            break

    multivariate: MultivariateResult | None = None
    numeric_features = [c for c in features_of_role(schema, "numerical") if c in current.columns]
    if isolation_forest_path and anomaly_threshold is not None and numeric_features:
        multivariate = multivariate_anomaly(
            current, reference, numeric_features, isolation_forest_path, anomaly_threshold
        )
    return BatchAnalysis(
        data_drift=data_drift, prediction_drift=prediction_drift, multivariate=multivariate
    )
