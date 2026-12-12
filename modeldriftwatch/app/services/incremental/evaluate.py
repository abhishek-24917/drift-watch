"""Champion-vs-challenger comparison: margin rule + evidence (Phase 5).

``vs_champion_delta`` is signed so positive always means "challenger better":
regression primary RMSE → champion − challenger; classification F1 →
challenger − champion. A challenger "beats" the champion only when the delta
clears a relative margin (default 5% of the champion's value) **and** there
are enough labeled rows — otherwise the honest verdict is insufficient evidence.
"""

from dataclasses import dataclass
from typing import Any

from modeldriftwatch.app.services.performance.metrics import PRIMARY_METRIC


@dataclass(frozen=True)
class ChallengerConfig:
    margin_relative: float = 0.05
    min_labeled: int = 100
    window_rows: int = 2000


def evaluate_challenger(
    challenger_type: str,
    champion_metrics: dict[str, float | None],
    challenger_metrics: dict[str, float | None],
    n_labeled: int,
    task_type: str,
    config: ChallengerConfig | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config = config or ChallengerConfig()
    primary = PRIMARY_METRIC.get(task_type, "rmse")
    champ_value = champion_metrics.get(primary)
    chall_value = challenger_metrics.get(primary)
    result: dict[str, Any] = {
        "type": challenger_type,
        "primary_metric": primary,
        "champion_value": champ_value,
        "challenger_value": chall_value,
        "vs_champion_delta": None,
        "margin_required": None,
        "beats_champion": False,
        "status": "evaluated",
        "n_labeled": n_labeled,
    }
    if extra:
        result.update(extra)
    if champ_value is None or chall_value is None:
        result.update(
            status="insufficient_labels",
            reason=f"Primary metric '{primary}' undefined for one side.",
        )
        return result
    if task_type == "regression":
        delta = float(champ_value - chall_value)
    else:
        delta = float(chall_value - champ_value)
    margin = config.margin_relative * abs(float(champ_value))
    result["vs_champion_delta"] = delta
    result["margin_required"] = margin
    if n_labeled < config.min_labeled:
        result.update(
            status="insufficient_labels",
            reason=f"Need ≥{config.min_labeled} labeled rows to judge (got {n_labeled}).",
        )
        return result
    result["beats_champion"] = bool(delta >= margin and delta > 0)
    result["reason"] = (
        f"{challenger_type} beats champion by {delta:.4g} on {primary} (margin {margin:.4g})."
        if result["beats_champion"]
        else f"{challenger_type} does not beat champion by the required margin on {primary}."
    )
    return result
