"""Detector benchmark harness (`make benchmark`).

Scores every detector against every simulator scenario × several seeds using
the simulator's ground-truth injection log:

- batch dual-gate (KS+PSI+effect, compare_dataframes in 200-row windows)
- per-feature ADWIN (temperature)
- error-stream ADWIN (regression |error|)
- Isolation Forest anomaly rate (200-row windows vs reference-calibrated threshold)

Metrics per run: detected (after injection), detection delay (rows), false
alarm (fires on stationary data or before the injection), and for the batch
detector the drifted-feature precision/recall at first detection.

Outputs (benchmarks/results/): results.csv (one row per detector×run),
summary.json (aggregates + runs, served by the API/frontend), and two Plotly
HTML figures. Deterministic for fixed seeds/rows.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from modeldriftwatch.app.services.drift.aggregate import compare_dataframes
from modeldriftwatch.app.services.drift.multivariate import (
    multivariate_anomaly,
    train_isolation_forest,
)
from modeldriftwatch.app.services.drift.numerical import DriftConfig
from modeldriftwatch.app.services.streaming.adwin_monitor import (
    ErrorStreamMonitor,
    FeatureADWINMonitor,
)
from modeldriftwatch.app.services.streaming.simulator import SCENARIOS, generate_scenario

TRUTH_FEATURES: dict[str, set[str]] = {
    "stationary": set(),
    "sudden_covariate": {"temperature"},
    "gradual_covariate": {"temperature"},
    "covariate_no_perf_loss": {"temperature"},
    "concept_no_input_drift": set(),
    "outlier_burst": {"temperature"},
    "quality_unit_change": {"temperature"},
    "missing_spike": {"temperature"},
}
DETECTORS = ["batch_ks_psi", "adwin_temperature", "error_adwin", "isolation_forest"]
WINDOW = 200
REFERENCE_ROWS = 500


def _row(scenario, seed, detector, injection_idx, detected_idx, features=None):
    truth = TRUTH_FEATURES[scenario]
    if detected_idx is None:
        return {
            "scenario": scenario,
            "seed": seed,
            "detector": detector,
            "injection_index": injection_idx,
            "detected_index": None,
            "delay": None,
            "detected": False,
            "false_alarm": False,
            "feature_precision": None,
            "feature_recall": None,
        }
    false_alarm = injection_idx is None or detected_idx < injection_idx
    precision = recall = None
    if features is not None:
        flagged = set(features)
        precision = (len(flagged & truth) / len(flagged)) if flagged else 1.0
        recall = (len(flagged & truth) / len(truth)) if truth else (1.0 if not flagged else 0.0)
    return {
        "scenario": scenario,
        "seed": seed,
        "detector": detector,
        "injection_index": injection_idx,
        "detected_index": int(detected_idx),
        "delay": None if injection_idx is None else int(detected_idx - injection_idx),
        "detected": not false_alarm,
        "false_alarm": bool(false_alarm),
        "feature_precision": precision,
        "feature_recall": recall,
    }


def _batch_detector(frame: pd.DataFrame):
    reference = frame.iloc[:REFERENCE_ROWS][["temperature"]]
    for start in range(REFERENCE_ROWS, len(frame) - WINDOW + 1, WINDOW):
        window = frame.iloc[start : start + WINDOW][["temperature"]]
        result = compare_dataframes(
            reference, window, feature_roles={"temperature": "numerical"}, config=DriftConfig()
        )
        flagged = [f.feature for f in result.feature_results if f.drifted]
        if flagged:
            return start + WINDOW, flagged
    return None, None


def _adwin_detector(frame: pd.DataFrame):
    monitor = FeatureADWINMonitor(["temperature"], delta=0.002)
    for i, value in enumerate(frame["temperature"].tolist()):
        events = monitor.update_row({"temperature": value}, i)
        if events:
            return i, ["temperature"]
    return None, None


def _error_detector(frame: pd.DataFrame):
    monitor = ErrorStreamMonitor(task_type="regression", delta=0.002)
    for i, row in enumerate(frame["prediction"].tolist()):
        events = monitor.update(row, frame["consumption"].iloc[i], i)
        if events:
            return i, []
    return None, None


def _isolation_detector(frame: pd.DataFrame, tmp_dir: Path):
    reference = frame.iloc[:REFERENCE_ROWS][["temperature"]]
    path = tmp_dir / "if_bench.joblib"
    threshold, path_str = train_isolation_forest(reference, ["temperature"], path)
    for start in range(REFERENCE_ROWS, len(frame) - WINDOW + 1, WINDOW):
        window = frame.iloc[start : start + WINDOW][["temperature"]]
        result = multivariate_anomaly(window, reference, ["temperature"], path_str, threshold)
        if result.binomial_p_value < 0.01 and result.anomaly_rate > 0.05:
            return start + WINDOW, ["temperature"]
    return None, None


def evaluate_run(scenario: str, seed: int, n_rows: int, tmp_dir: Path) -> list[dict[str, Any]]:
    sim = generate_scenario(scenario, seed=seed, n_rows=n_rows)
    frame = sim.frame
    injection_idx = sim.injections[0]["index"] if sim.injections else None

    batch_idx, batch_feats = _batch_detector(frame)
    adwin_idx, adwin_feats = _adwin_detector(frame)
    error_idx, _ = _error_detector(frame)
    iso_idx, iso_feats = _isolation_detector(frame, tmp_dir)

    return [
        _row(scenario, seed, "batch_ks_psi", injection_idx, batch_idx, batch_feats),
        _row(scenario, seed, "adwin_temperature", injection_idx, adwin_idx, adwin_feats),
        _row(scenario, seed, "error_adwin", injection_idx, error_idx),
        _row(scenario, seed, "isolation_forest", injection_idx, iso_idx, iso_feats),
    ]


APPLICABLE_SCENARIOS: dict[str, set[str]] = {
    # Input-drift detectors should fire where temperature truly drifts...
    "batch_ks_psi": {s for s, feats in TRUTH_FEATURES.items() if feats},
    "adwin_temperature": {s for s, feats in TRUTH_FEATURES.items() if feats},
    "isolation_forest": {s for s, feats in TRUTH_FEATURES.items() if feats},
    # ...the error detector should fire where the relationship breaks (concept shift).
    "error_adwin": {"concept_no_input_drift"},
}


def wilson_ci(successes: int, n: int, z: float = 1.959964) -> list[float]:
    """Wilson score 95% interval for a binomial proportion."""
    if n <= 0:
        return [0.0, 1.0]
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return [max(0.0, center - half), min(1.0, center + half)]


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-detector aggregates: detection rate, mean delay, false-alarm rates."""
    summary: dict[str, Any] = {}
    for detector in DETECTORS:
        drows = [r for r in rows if r["detector"] == detector]
        injected = [r for r in drows if r["injection_index"] is not None]
        stationary = [r for r in drows if r["injection_index"] is None]
        detected = [r for r in injected if r["detected"]]
        applicable = [r for r in injected if r["scenario"] in APPLICABLE_SCENARIOS[detector]]
        applicable_detected = [r for r in applicable if r["detected"]]
        applicable_delays = [r["delay"] for r in applicable_detected if r["delay"] is not None]
        delays = [r["delay"] for r in detected if r["delay"] is not None]
        precisions = [r["feature_precision"] for r in drows if r["feature_precision"] is not None]
        recalls = [r["feature_recall"] for r in drows if r["feature_recall"] is not None]
        stationary_fa = [r["false_alarm"] for r in stationary]
        per_scenario: dict[str, Any] = {}
        for scenario in sorted({r["scenario"] for r in drows}):
            srows = [r for r in drows if r["scenario"] == scenario]
            sinj = [r for r in srows if r["injection_index"] is not None]
            sdet = [r for r in sinj if r["detected"]]
            sdelays = [r["delay"] for r in sdet if r["delay"] is not None]
            per_scenario[scenario] = {
                "n_runs": len(srows),
                "detection_rate": (len(sdet) / len(sinj)) if sinj else None,
                "detection_ci95": wilson_ci(len(sdet), len(sinj)) if sinj else None,
                "false_alarm_rate": float(np.mean([r["false_alarm"] for r in srows])),
                "mean_delay_rows": float(np.mean(sdelays)) if sdelays else None,
            }
        summary[detector] = {
            "n_runs": len(drows),
            "detection_rate_injected": (len(detected) / len(injected)) if injected else None,
            "detection_rate_applicable": (
                len(applicable_detected) / len(applicable) if applicable else None
            ),
            "detection_rate_applicable_ci95": wilson_ci(len(applicable_detected), len(applicable))
            if applicable
            else None,
            "false_alarm_stationary_ci95": wilson_ci(
                int(sum(1 for f in stationary_fa if f)), len(stationary_fa)
            )
            if stationary_fa
            else None,
            "per_scenario": per_scenario,
            "mean_delay_rows": float(np.mean(delays)) if delays else None,
            "median_delay_rows": float(np.median(delays)) if delays else None,
            "mean_delay_applicable": float(np.mean(applicable_delays))
            if applicable_delays
            else None,
            "false_alarm_rate_stationary": (
                float(np.mean([r["false_alarm"] for r in stationary])) if stationary else None
            ),
            "pre_injection_false_alarm_rate": (
                float(np.mean([r["false_alarm"] for r in injected])) if injected else None
            ),
            "mean_feature_precision": float(np.mean(precisions)) if precisions else None,
            "mean_feature_recall": float(np.mean(recalls)) if recalls else None,
        }
    return summary


def make_figures(rows: list[dict[str, Any]], out_dir: Path) -> None:
    import plotly.express as px

    df = pd.DataFrame(rows)
    detected = df[df["detected"] & df["delay"].notna()]
    if not detected.empty:
        fig = px.bar(
            detected,
            x="scenario",
            y="delay",
            color="detector",
            title="Detection delay (rows after injection) by scenario × detector",
            labels={"delay": "rows after injection"},
        )
        fig.write_html(out_dir / "delay_by_scenario.html", include_plotlyjs="cdn")
    fa = df.groupby(["detector", "scenario"])["false_alarm"].mean().reset_index()
    fig2 = px.bar(
        fa,
        x="scenario",
        y="false_alarm",
        color="detector",
        title="False-alarm rate by scenario × detector (pre-injection or stationary)",
        labels={"false_alarm": "share of runs with a false alarm"},
    )
    fig2.write_html(out_dir / "false_alarm_by_scenario.html", include_plotlyjs="cdn")


def run_benchmarks(
    seeds: list[int] | dict[str, list[int]],
    n_rows: int,
    out_dir: Path,
    scenarios: list[str] | None = None,
) -> dict[str, Any]:
    scenarios = scenarios or SCENARIOS
    seeds_by_scenario: dict[str, list[int]] = (
        seeds if isinstance(seeds, dict) else {s: list(seeds) for s in scenarios}
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_dir / "_tmp"
    tmp_dir.mkdir(exist_ok=True)
    rows: list[dict[str, Any]] = []
    for scenario in scenarios:
        for seed in seeds_by_scenario.get(scenario, []):
            rows.extend(evaluate_run(scenario, seed, n_rows, tmp_dir))
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "config": {
            "seeds": seeds_by_scenario[scenarios[0]] if scenarios else [],
            "seeds_by_scenario": seeds_by_scenario,
            "n_rows": n_rows,
            "scenarios": scenarios,
            "window": WINDOW,
            "reference_rows": REFERENCE_ROWS,
        },
        "detectors": aggregate(rows),
        "runs": rows,
    }
    pd.DataFrame(rows).to_csv(out_dir / "results.csv", index=False)
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf-8"
    )
    make_figures(rows, out_dir)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="ModelDriftWatch detector benchmarks")
    parser.add_argument("--seeds", type=int, default=30, help="seeds per scenario (0..n-1)")
    parser.add_argument(
        "--stationary-seeds",
        type=int,
        default=100,
        help="seeds for the stationary scenario (false-alarm estimation)",
    )
    parser.add_argument("--rows", type=int, default=2000)
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--quick", action="store_true", help="2 seeds × 1000 rows")
    args = parser.parse_args()
    if args.quick:
        seeds_by_scenario = {s: list(range(2)) for s in SCENARIOS}
        rows = 1000
    else:
        seeds_by_scenario = {
            s: list(range(args.stationary_seeds if s == "stationary" else args.seeds))
            for s in SCENARIOS
        }
        rows = args.rows
    summary = run_benchmarks(seeds_by_scenario, rows, Path(args.out))
    print(json.dumps(summary["detectors"], indent=2))
    print(f"Results written to {args.out}/results.csv, summary.json, and figures.")


if __name__ == "__main__":
    main()
