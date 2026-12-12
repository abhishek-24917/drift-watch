"""Per-feature ADWIN + error-stream monitors (docs/methodology.md §6).

Batch tests (§1) compare windows against a fixed reference. ADWIN instead
maintains an adaptive window with no fixed reference: it detects when the
mean of the recent window changes significantly. The two views are
complementary and both are surfaced — a stream detection is a *hint* to run a
batch comparison, not a verdict on its own.

River 0.27 protocol: ``update()`` returns None; read ``drift_detected`` after
each update (see app/adapters/river_adapter.py).
"""

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from modeldriftwatch.app.adapters.river_adapter import (
    detection_state,
    drift_detected,
    make_adwin,
    make_binary_error_detector,
)

ERROR_FEATURE = "__error__"


@dataclass(frozen=True)
class StreamEventData:
    feature: str
    detector: str
    index: int
    value: float
    params: dict[str, Any] = field(default_factory=dict)


class FeatureADWINMonitor:
    """One ADWIN instance per monitored numeric feature."""

    def __init__(self, features: list[str], delta: float = 0.002) -> None:
        self.features = list(features)
        self.delta = float(delta)
        self._detectors: dict[str, Any] = {f: make_adwin(self.delta) for f in self.features}

    def update_row(self, row: dict[str, Any], index: int) -> list[StreamEventData]:
        events: list[StreamEventData] = []
        for feature in self.features:
            raw = row.get(feature)
            if raw is None:
                continue
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(value):
                continue
            detector = self._detectors[feature]
            detector.update(value)
            if drift_detected(detector):
                params = {"delta": self.delta, **detection_state(detector)}
                events.append(
                    StreamEventData(
                        feature=feature, detector="adwin", index=index, value=value, params=params
                    )
                )
        return events


class ErrorStreamMonitor:
    """Concept-drift signal from the error stream once labels arrive.

    Regression: ADWIN on absolute error. Classification: ADWIN on 0/1 error
    plus a binary detector (DDM by default) on the same stream.
    """

    def __init__(
        self, task_type: str = "regression", delta: float = 0.002, binary_detector: str = "ddm"
    ) -> None:
        self.task_type = task_type
        self.delta = float(delta)
        self._adwin = make_adwin(self.delta)
        self._binary_name = binary_detector
        self._binary = (
            make_binary_error_detector(binary_detector) if task_type != "regression" else None
        )

    def update(self, prediction: Any, label: Any, index: int) -> list[StreamEventData]:
        if prediction is None or label is None:
            return []
        events: list[StreamEventData] = []
        if self.task_type == "regression":
            try:
                error = abs(float(prediction) - float(label))
            except (TypeError, ValueError):
                return []
            if not np.isfinite(error):
                return []
            self._adwin.update(error)
            if drift_detected(self._adwin):
                events.append(
                    StreamEventData(
                        feature=ERROR_FEATURE,
                        detector="adwin_error",
                        index=index,
                        value=float(error),
                        params={
                            "delta": self.delta,
                            "task_type": self.task_type,
                            **detection_state(self._adwin),
                        },
                    )
                )
            return events

        is_error = 0 if str(prediction) == str(label) else 1
        self._adwin.update(float(is_error))
        if drift_detected(self._adwin):
            events.append(
                StreamEventData(
                    feature=ERROR_FEATURE,
                    detector="adwin_error",
                    index=index,
                    value=float(is_error),
                    params={
                        "delta": self.delta,
                        "task_type": self.task_type,
                        **detection_state(self._adwin),
                    },
                )
            )
        if self._binary is not None:
            self._binary.update(int(is_error))
            if drift_detected(self._binary):
                events.append(
                    StreamEventData(
                        feature=ERROR_FEATURE,
                        detector=self._binary_name,
                        index=index,
                        value=float(is_error),
                        params={"task_type": self.task_type, **detection_state(self._binary)},
                    )
                )
        return events


@dataclass
class StreamProcessor:
    """Combined per-row processor used by both the simulator endpoint and the async manager."""

    feature_monitor: FeatureADWINMonitor
    error_monitor: ErrorStreamMonitor | None
    prediction_column: str | None = None
    target_column: str | None = None

    def process_row(self, row: dict[str, Any], index: int) -> list[StreamEventData]:
        events = self.feature_monitor.update_row(row, index)
        if self.error_monitor is not None and self.prediction_column and self.target_column:
            events.extend(
                self.error_monitor.update(
                    row.get(self.prediction_column), row.get(self.target_column), index
                )
            )
        return events
