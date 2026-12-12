"""Second real-data case study: INSECTS (abrupt) mosquito sensor stream.

Dataset: INSECTS abrupt_balanced (52,848 rows, 33 numeric features, 6 balanced
classes) from the CC BY 4.0 Zenodo benchmark archive
(https://doi.org/10.5281/zenodo.18621582, datasets.zip → datasets/real/
INSECTS abrupt_balanced.csv). The stream's abrupt temperature changes induce
documented concept drift; literature-reported change points for the abrupt
variant are at stream positions 14,352 / 19,500 / 33,240 / 38,682 / 39,510
(Souza et al. INSECTS datasets, via the stream-learning literature).

Protocol mirrors the Elec2 study: frozen HistGradientBoosting baseline on the
first 8,000 rows, remaining rows streamed in 1,000-row batches (multiclass
project), labels submitted 2 batches late. Outputs land in
docs/case-study/insects/ (results.csv/json + Plotly figures).

Download: the 323 MB Zenodo zip is cached under the OS temp dir
(set INSECTS_CSV to a local extracted CSV to skip the download).
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = Path(__file__).parent
OUT = HERE / "insects"
ZENODO_URL = "https://zenodo.org/records/18621582/files/datasets.zip?download=1"
MEMBER = "datasets/real/INSECTS abrupt_balanced.csv"
TRAIN_ROWS = 8_000
BATCH = 1_000
LABEL_DELAY = 2
KNOWN_CHANGEPOINTS = [14_352, 19_500, 33_240, 38_682, 39_510]


def load_insects() -> pd.DataFrame:
    env_csv = os.environ.get("INSECTS_CSV")
    if env_csv:
        frame = pd.read_csv(env_csv)
    else:
        cache = Path(tempfile.gettempdir()) / "modeldriftwatch-zenodo-datasets.zip"
        if not cache.exists():
            req = urllib.request.Request(
                ZENODO_URL, headers={"User-Agent": "modeldriftwatch-case-study"}
            )
            with urllib.request.urlopen(req, timeout=300) as r, open(cache, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
        with zipfile.ZipFile(cache) as z:
            frame = pd.read_csv(io.BytesIO(z.read(MEMBER)))
    features = [c for c in frame.columns if c != "class"]
    frame["target"] = frame["class"].astype(int)
    frame["row_key"] = range(len(frame))
    return frame[["row_key", *features, "target"]]


def main() -> None:
    from fastapi.testclient import TestClient
    from modeldriftwatch.app.config import Settings
    from modeldriftwatch.app.db.models import Base
    from modeldriftwatch.app.main import create_app
    from modeldriftwatch.client import ModelDriftWatchClient

    frame = load_insects()
    features = [c for c in frame.columns if c not in ("row_key", "target")]
    train = frame.iloc[:TRAIN_ROWS]
    rest = frame.iloc[TRAIN_ROWS:].reset_index(drop=True)
    model = HistGradientBoostingClassifier(random_state=42)
    model.fit(train[features], train["target"])
    train_accuracy = float(model.score(train[features], train["target"]))
    rest = rest.copy()
    rest["prediction"] = model.predict(rest[features]).astype(int)
    reference = train.copy()
    reference["prediction"] = model.predict(train[features]).astype(int)

    tmp = Path(tempfile.mkdtemp())
    settings = Settings(database_url=f"sqlite:///{tmp}/ins.db", storage_dir=tmp / "store")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    rows: list[dict[str, object]] = []
    with TestClient(app) as raw:
        client = ModelDriftWatchClient(http_client=raw)
        pid = client.create_project("insects-case-study", task_type="multiclass")["id"]
        client.log_batch(pid, reference, reference=True)
        pending: list[tuple[int, pd.DataFrame]] = []
        for start in range(0, len(rest), BATCH):
            batch_frame = rest.iloc[start : start + BATCH]
            result = client.log_batch(pid, batch_frame.drop(columns=["target"]))
            batch_id = result["batch_id"]
            run = raw.get(f"/api/v1/projects/{pid}/drift/runs?limit=1").json()[0]
            pred_feats = (run.get("prediction_drift") or {}).get("features", [])
            pred_drift = any(f.get("drifted") for f in pred_feats)
            pending.append(
                (batch_id, batch_frame[["row_key", "target"]].rename(columns={"target": "label"}))
            )
            accuracy: float | None = None
            action: str | None = None
            if len(pending) > LABEL_DELAY:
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
            print(rows[-1], flush=True)

    out = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT / "results.csv", index=False)
    labeled = out.dropna(subset=["latest_labeled_accuracy"])
    drift_starts = out.loc[out["dataset_drift"], "row_start"].tolist()
    summary = {
        "dataset": "INSECTS abrupt_balanced (Zenodo 10.5281/zenodo.18621582)",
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
        "known_changepoints": KNOWN_CHANGEPOINTS,
        "first_dataset_drift_at_row": int(drift_starts[0]) if drift_starts else None,
        "drift_batches_after_each_changepoint": {
            str(cp): int(sum(1 for s in drift_starts if s >= cp)) for cp in KNOWN_CHANGEPOINTS
        },
    }
    (OUT / "results.json").write_text(json.dumps(summary, indent=2, default=str))
    _figures(out)
    print(json.dumps(summary, indent=2, default=str))


def _figures(out: pd.DataFrame) -> None:
    import plotly.graph_objects as go

    (OUT / "figures").mkdir(parents=True, exist_ok=True)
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
    for cp in KNOWN_CHANGEPOINTS:
        fig.add_vline(x=cp, line_dash="dash", line_color="red")
    fig.update_layout(
        title="INSECTS abrupt — measured accuracy (red dashes = literature changepoints)",
        xaxis_title="stream row",
        yaxis_title="accuracy",
    )
    fig.write_html(OUT / "figures" / "accuracy_over_time.html", include_plotlyjs="cdn")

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
    for cp in KNOWN_CHANGEPOINTS:
        fig2.add_vline(x=cp, line_dash="dash", line_color="red")
    fig2.update_layout(title="INSECTS abrupt — drift signals per batch", xaxis_title="stream row")
    fig2.write_html(OUT / "figures" / "drift_signals.html", include_plotlyjs="cdn")


if __name__ == "__main__":
    main()
