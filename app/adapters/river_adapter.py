"""River adapter — the only module allowed to import river.

Verified against installed river 0.27.0 (2026-12-09) by running detectors:
- ``river.drift.ADWIN(delta)`` — ``update(x)`` returns **None** (API changed vs
  older River); read ``.drift_detected`` (bool), ``.width``, ``.estimation``
  (properties) AFTER each update. The detector resets itself on the next
  update after a detection, so read state immediately.
- ``river.drift.binary.DDM / EDDM / HDDMA`` — same protocol on 0/1 errors;
  DDM also exposes ``.warning_detected``.
Probe results: ADWIN detected a +3σ sudden shift 11 rows after onset; 0 false
alarms on 2,000 stationary rows at delta=0.002.
"""

from typing import Any, cast


def make_adwin(delta: float = 0.002) -> Any:
    """Construct a configured ``river.drift.ADWIN`` detector."""
    from river.drift import ADWIN

    return ADWIN(delta=float(delta))


def make_binary_error_detector(name: str = "ddm") -> Any:
    """Construct a 0/1 error-stream detector: 'ddm' | 'eddm' | 'hddma'."""
    from river.drift.binary import DDM, EDDM, HDDMA

    constructors: dict[str, Any] = {"ddm": DDM, "eddm": EDDM, "hddma": HDDMA}
    key = name.lower()
    if key not in constructors:
        raise ValueError(
            f"Unknown binary error detector '{name}'. Choose from {sorted(constructors)}."
        )
    return cast(Any, constructors[key]())


def drift_detected(detector: Any) -> bool:
    return bool(getattr(detector, "drift_detected", False))


def detection_state(detector: Any) -> dict[str, float]:
    """Best-effort numeric state snapshot (width/estimation/n_detections when present)."""
    state: dict[str, float] = {}
    for attr in ("width", "estimation", "n_detections"):
        value = getattr(detector, attr, None)
        if isinstance(value, (int, float)):
            state[attr] = float(value)
    return state
