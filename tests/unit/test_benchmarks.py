"""Benchmark harness: scoring logic on a small run + aggregate semantics (Phase 9)."""

from benchmarks.run_benchmarks import DETECTORS, aggregate, evaluate_run


def test_evaluate_run_stationary_no_false_alarms_except_if(tmp_path) -> None:  # type: ignore[no-untyped-def]
    rows = evaluate_run("stationary", seed=0, n_rows=1000, tmp_dir=tmp_path)
    assert [r["detector"] for r in rows] == DETECTORS
    by_detector = {r["detector"]: r for r in rows}
    # Batch/ADWIN/error detectors must not fire on stationary data.
    for name in ("batch_ks_psi", "adwin_temperature", "error_adwin"):
        assert by_detector[name]["detected"] is False
        assert by_detector[name]["false_alarm"] is False


def test_evaluate_run_concept_only_error_detector(tmp_path) -> None:  # type: ignore[no-untyped-def]
    rows = evaluate_run("concept_no_input_drift", seed=0, n_rows=2000, tmp_dir=tmp_path)
    by_detector = {r["detector"]: r for r in rows}
    assert by_detector["error_adwin"]["detected"] is True
    assert (
        by_detector["error_adwin"]["delay"] is not None
        and by_detector["error_adwin"]["delay"] < 300
    )
    assert by_detector["batch_ks_psi"]["detected"] is False
    assert by_detector["adwin_temperature"]["detected"] is False


def test_aggregate_applicable_rates() -> None:
    rows = [
        {
            "detector": "error_adwin",
            "scenario": "concept_no_input_drift",
            "injection_index": 100,
            "detected": True,
            "false_alarm": False,
            "delay": 20,
            "feature_precision": None,
            "feature_recall": None,
        },
        {
            "detector": "error_adwin",
            "scenario": "stationary",
            "injection_index": None,
            "detected": False,
            "false_alarm": False,
            "delay": None,
            "feature_precision": None,
            "feature_recall": None,
        },
    ]
    summary = aggregate(rows)
    assert summary["error_adwin"]["detection_rate_applicable"] == 1.0
    assert summary["error_adwin"]["mean_delay_applicable"] == 20.0
    assert summary["error_adwin"]["false_alarm_rate_stationary"] == 0.0
