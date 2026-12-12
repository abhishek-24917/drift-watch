"""River prequential + LightGBM window challengers, margin rule (Phase 5)."""

import numpy as np
import pandas as pd
from modeldriftwatch.app.services.incremental.evaluate import ChallengerConfig, evaluate_challenger
from modeldriftwatch.app.services.incremental.lgbm_challenger import train_window_challenger
from modeldriftwatch.app.services.incremental.river_challenger import RiverChallenger
from modeldriftwatch.app.services.performance.metrics import compute_metrics


def _synthetic(n: int, seed: int = 0, flip_at: int | None = None):
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(0, 1, n), rng.normal(0, 1, n)
    y = 2 * x1 - x2 + rng.normal(0, 0.3, n)
    if flip_at is not None:
        y[flip_at:] = -2 * x1[flip_at:] + x2[flip_at:] + 5 + rng.normal(0, 0.3, n - flip_at)
    frame = pd.DataFrame({"x1": x1, "x2": x2})
    return frame, pd.Series(y)


def test_river_challenger_adapts_after_flip() -> None:
    frame, y = _synthetic(1200, flip_at=800)
    challenger = RiverChallenger("regression", ["x1", "x2"], window=100)
    challenger.fit_frame(frame, y)
    metrics = challenger.rolling_metrics()
    assert metrics["rmse"] is not None and metrics["rmse"] < 0.5  # adapted to flipped regime


def test_river_challenger_prequential_first_prediction_none() -> None:
    challenger = RiverChallenger("regression", ["x"])
    assert challenger.learn_one({"x": 1.0}, 2.0, 0) is None
    assert challenger.learn_one({"x": 1.0}, 2.0, 1) is not None


def test_lgbm_challenger_beats_biased_champion_on_holdout() -> None:
    frame, y = _synthetic(600, seed=1)
    champion_pred = y + 5.0  # badly biased champion
    model, _train, test_sl = train_window_challenger(frame, y, "regression")
    chall_metrics = compute_metrics(
        y.iloc[test_sl], pd.Series(model.predict(frame.iloc[test_sl])), task_type="regression"
    )
    champ_metrics = compute_metrics(
        y.iloc[test_sl], champion_pred.iloc[test_sl], task_type="regression"
    )
    result = evaluate_challenger(
        "lgbm",
        champ_metrics,
        chall_metrics,
        int(test_sl.stop - test_sl.start) if test_sl.stop else len(y),
        "regression",
    )
    assert result["beats_champion"] is True
    assert result["vs_champion_delta"] > 4


def test_margin_rule_requires_relative_improvement_and_labels() -> None:
    cfg = ChallengerConfig(margin_relative=0.05, min_labeled=100)
    # Tiny improvement below 5% margin: not beating.
    result = evaluate_challenger("river", {"rmse": 1.0}, {"rmse": 0.99}, 500, "regression", cfg)
    assert result["beats_champion"] is False
    # Big improvement but too few labels: insufficient, not a verdict.
    result = evaluate_challenger("river", {"rmse": 1.0}, {"rmse": 0.1}, 20, "regression", cfg)
    assert result["status"] == "insufficient_labels"
    assert result["beats_champion"] is False


def test_river_classifier_challenger() -> None:
    rng = np.random.default_rng(3)
    n = 800
    x = rng.normal(0, 1, n)
    y = pd.Series((x > 0).astype(int))
    frame = pd.DataFrame({"x": x})
    challenger = RiverChallenger("binary", ["x"], window=200)
    challenger.fit_frame(frame, y)
    metrics = challenger.rolling_metrics()
    assert metrics.get("accuracy", 0) > 0.8
