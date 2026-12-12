"""Majority-class baseline + retrain-on-window recovery for both case studies.

Standalone (no app/API): operates on the raw streams.
- Majority baseline: always predict the training window's majority class.
- Recovery: at each batch, retrain HistGradientBoosting on the most recent
  TRAIN_ROWS rows whose labels would have arrived by then (delay-batched),
  and score the current batch. Compares frozen champion vs recovery curve.

Outputs: recovery_results.json next to this script; per-batch CSVs under
recovery/elec2.csv and recovery/insects.csv.

Run:  python docs/case-study/recovery_analysis.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))


def _recovery_curve(
    frame: pd.DataFrame, features: list[str], train_rows: int, batch: int, delay: int
) -> pd.DataFrame:
    train = frame.iloc[:train_rows]
    rest = frame.iloc[train_rows:].reset_index(drop=True)
    majority = int(train["target"].mode().iloc[0])
    frozen = HistGradientBoostingClassifier(random_state=42)
    frozen.fit(train[features], train["target"])
    rows: list[dict[str, float | int]] = []
    for start in range(0, len(rest), batch):
        batch_frame = rest.iloc[start : start + batch]
        # Labels available now: everything up to (start - delay*barch) streamed rows.
        available_end = train_rows + max(0, start - delay * batch)
        window = frame.iloc[max(0, available_end - train_rows) : available_end]
        recovered = HistGradientBoostingClassifier(random_state=42)
        recovered.fit(window[features], window["target"])
        rows.append(
            {
                "row_start": int(train_rows + start),
                "majority_accuracy": float((batch_frame["target"] == majority).mean()),
                "frozen_accuracy": float(
                    (
                        frozen.predict(batch_frame[features]) == batch_frame["target"].to_numpy()
                    ).mean()
                ),
                "recovery_accuracy": float(
                    (
                        recovered.predict(batch_frame[features]) == batch_frame["target"].to_numpy()
                    ).mean()
                ),
            }
        )
        print(rows[-1], flush=True)
    return pd.DataFrame(rows)


def main() -> None:
    from run_case_study import load_elec2
    from run_insects import load_insects

    out_dir = HERE / "recovery"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, object] = {}

    elec = load_elec2()
    elec_features = [c for c in elec.columns if c not in ("row_key", "target")]
    elec_curve = _recovery_curve(elec, elec_features, train_rows=10_000, batch=1_000, delay=2)
    elec_curve.to_csv(out_dir / "elec2.csv", index=False)
    summary["elec2"] = {
        "majority_mean_accuracy": float(elec_curve["majority_accuracy"].mean()),
        "frozen_mean_accuracy": float(elec_curve["frozen_accuracy"].mean()),
        "recovery_mean_accuracy": float(elec_curve["recovery_accuracy"].mean()),
        "recovery_min_accuracy": float(elec_curve["recovery_accuracy"].min()),
        "recovery_last_accuracy": float(elec_curve["recovery_accuracy"].iloc[-1]),
    }

    insects = load_insects()
    ins_features = [c for c in insects.columns if c not in ("row_key", "target")]
    ins_curve = _recovery_curve(insects, ins_features, train_rows=8_000, batch=1_000, delay=2)
    ins_curve.to_csv(out_dir / "insects.csv", index=False)
    summary["insects"] = {
        "majority_mean_accuracy": float(ins_curve["majority_accuracy"].mean()),
        "frozen_mean_accuracy": float(ins_curve["frozen_accuracy"].mean()),
        "recovery_mean_accuracy": float(ins_curve["recovery_accuracy"].mean()),
        "recovery_min_accuracy": float(ins_curve["recovery_accuracy"].min()),
        "recovery_last_accuracy": float(ins_curve["recovery_accuracy"].iloc[-1]),
        "chance_accuracy": 1.0 / 6.0,
    }
    (HERE / "recovery_results.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
