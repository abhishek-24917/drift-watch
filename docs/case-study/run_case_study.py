"""Real-data case study: Elec2 electricity stream through ModelDriftWatch.

Reproducible: downloads the Elec2/Electricity dataset via River if needed
(https://maxhalford.github.io/files/datasets/electricity.zip, the River
distribution of the NSW electricity market data documented by Harries &
Horn (1996) / the Elec2 stream in "River" (Montiel et al.)), trains a frozen
baseline on the first window, then streams the remaining rows in batches
through the app (in-process TestClient + the Phase-3 client SDK). Labels are
submitted two batches late, to mimic delayed ground truth.

Outputs (written next to this script):
- results.csv      per-batch signals
- results.json     headline numbers copied into docs/case-study.md
- figures/*.html   Plotly figures (accuracy, drift signals over time)

Run:  python docs/case-study/run_case_study.py [--seed 7 --delay 5 --out-dir PATH]
Defaults (seed 42, delay 2, this directory) reproduce the committed results.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = Path(__file__).parent
FEATURES = ["day", "period", "nswprice", "nswdemand", "vicprice", "vicdemand", "transfer"]
TRAIN_ROWS = 10_000
BATCH = 1_000
LABEL_DELAY_BATCHES = 2


def load_elec2() -> pd.DataFrame:
    from river import datasets

    records = []
    for x, y in datasets.Elec2().take(100_000):
        records.append({**x, "label": y})
    frame = pd.DataFrame(records)
    frame["target"] = frame["label"].map({True: 1, False: 0, "UP": 1, "DOWN": 0}).astype(int)
    frame["row_key"] = range(len(frame))
    return frame[["row_key", *FEATURES, "target"]]


def main(seed: int = 42, delay: int = 2, out_dir: Path = HERE) -> None:
    from fastapi.testclient import TestClient
    from modeldriftwatch.app.config import Settings
    from modeldriftwatch.app.db.models import Base
    from modeldriftwatch.app.main import create_app
    from modeldriftwatch.client import ModelDriftWatchClient

    frame = load_elec2()
    train = frame.iloc[:TRAIN_ROWS]
    rest = frame.iloc[TRAIN_ROWS:].reset_index(drop=True)
    model = HistGradientBoostingClassifier(random_state=seed)
    model.fit(train[FEATURES], train["target"])
    train_accuracy = float(model.score(train[FEATURES], train["target"]))
    rest = rest.copy()
    rest["prediction"] = model.predict(rest[FEATURES]).astype(int)
    # Baseline reference carries its own predictions/targets (model-less mode).
    reference = train.copy()
    reference["prediction"] = model.predict(train[FEATURES]).astype(int)

    tmp = Path(tempfile.mkdtemp())
    settings = Settings(database_url=f"sqlite:///{tmp}/cs.db", storage_dir=tmp / "store")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    rows: list[dict[str, object]] = []
    with TestClient(app) as raw:
        client = ModelDriftWatchClient(http_client=raw)
        pid = client.create_project("elec2-case-study", task_type="binary")["id"]
        client.log_batch(pid, reference, reference=True)
        pending: list[tuple[int, pd.DataFrame]] = []  # (batch_id, delayed labels)
        for start in range(0, len(rest), BATCH):
            batch_frame = rest.iloc[start : start + BATCH]
            result = client.log_batch(pid, batch_frame.drop(columns=["target"]))
            batch_id = result["batch_id"]
            # Fetch the full drift run for prediction-drift + feature detail.
            run = raw.get(f"/api/v1/projects/{pid}/drift/runs?limit=1").json()[0]
            pred_feats = (run.get("prediction_drift") or {}).get("features", [])
            pred_drift = any(f.get("drifted") for f in pred_feats)

            pending.append(
                (batch_id, batch_frame[["row_key", "target"]].rename(columns={"target": "label"}))
            )
            accuracy: float | None = None
            action: str | None = None
            if len(pending) > delay:
                old_id, old_labels = pending.pop(0)
                client.submit_labels(pid, old_id, old_labels)
                snaps = raw.get(f"/api/v1/projects/{pid}/performance?limit=1").json()
                if snaps:
                    accuracy = snaps[0]["metrics"].get("accuracy")
                rec = raw.post(f"/api/v1/projects/{pid}/recommendation/evaluate").json()
                action = rec["action"]
            rows.append(
                {
                    "batch_index": start // BATCH,
                    "row_start": int(TRAIN_ROWS + start),
                    "batch_id": batch_id,
                    "dataset_drift": bool(run["dataset_drift"]),
                    "drifted_feature_share": run["drifted_feature_share"],
                    "prediction_drift": bool(pred_drift),
                    "latest_labeled_accuracy": accuracy,
                    "recommendation_action": action,
                }
            )
            print(rows[-1])

    out = pd.DataFrame(rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_dir / "results.csv", index=False)
    labeled = out.dropna(subset=["latest_labeled_accuracy"])
    summary = {
        "dataset": "Elec2 (Electricity, NSW market) via River distribution",
        "rows_total": int(len(frame)),
        "train_rows": TRAIN_ROWS,
        "batch_rows": BATCH,
        "batches_streamed": int(len(out)),
        "train_accuracy_on_train_window": train_accuracy,
        "batches_with_dataset_drift": int(out["dataset_drift"].sum()),
        "batches_with_prediction_drift": int(out["prediction_drift"].sum()),
        "first_accuracy": float(labeled.iloc[0]["latest_labeled_accuracy"])
        if len(labeled)
        else None,
        "last_accuracy": float(labeled.iloc[-1]["latest_labeled_accuracy"])
        if len(labeled)
        else None,
        "min_accuracy": float(labeled["latest_labeled_accuracy"].min()) if len(labeled) else None,
        "recommendation_counts": out["recommendation_action"].value_counts(dropna=False).to_dict(),
        "seed": seed,
        "label_delay_batches": delay,
    }
    (out_dir / "results.json").write_text(json.dumps(summary, indent=2, default=str))
    _figures(out, out_dir)
    print(json.dumps(summary, indent=2, default=str))


def _figures(out: pd.DataFrame, out_dir: Path = HERE) -> None:
    import plotly.graph_objects as go

    (out_dir / "figures").mkdir(parents=True, exist_ok=True)
    x = out["row_start"]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x,
            y=out["latest_labeled_accuracy"],
            mode="lines+markers",
            name="latest labeled accuracy",
        )
    )
    fig.update_layout(
        title="Elec2 case study — measured accuracy (delayed labels)",
        xaxis_title="stream row",
        yaxis_title="accuracy",
    )
    fig.write_html(out_dir / "figures" / "accuracy_over_time.html", include_plotlyjs="cdn")

    fig2 = go.Figure()
    fig2.add_trace(
        go.Scatter(
            x=x, y=out["drifted_feature_share"], mode="lines+markers", name="drifted feature share"
        )
    )
    fig2.add_trace(
        go.Scatter(
            x=x,
            y=out["dataset_drift"].astype(int),
            mode="lines+markers",
            name="dataset drift (0/1)",
        )
    )
    fig2.add_trace(
        go.Scatter(
            x=x,
            y=out["prediction_drift"].astype(int),
            mode="lines+markers",
            name="prediction drift (0/1)",
        )
    )
    fig2.update_layout(title="Elec2 case study — drift signals per batch", xaxis_title="stream row")
    fig2.write_html(out_dir / "figures" / "drift_signals.html", include_plotlyjs="cdn")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--delay", type=int, default=2)
    parser.add_argument("--out-dir", type=Path, default=HERE)
    args = parser.parse_args()
    main(seed=args.seed, delay=args.delay, out_dir=args.out_dir)
