"""Delayed labels → snapshots → before/after comparison (Phase 3 API)."""

from collections.abc import Iterator

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app


@pytest.fixture()
def client(tmp_path) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'perf.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def _frame(rng: np.random.Generator, n: int = 600, pred_bias: float = 0.0) -> pd.DataFrame:
    temperature = rng.normal(20, 3, n)
    prediction = temperature * 0.5 + 1.0 + pred_bias
    return pd.DataFrame(
        {
            "row_key": [f"r{i}" for i in range(n)],
            "temperature": temperature,
            "prediction": prediction,
            "target": temperature * 0.5 + 1.0 + rng.normal(0, 0.2, n),
        }
    )


def _setup_project(client: TestClient) -> int:
    resp = client.post("/api/v1/projects", json={"name": "perf-project", "task_type": "regression"})
    assert resp.status_code == 201, resp.text
    pid = int(resp.json()["id"])
    rng = np.random.default_rng(0)
    ref = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("ref.csv", _frame(rng).to_csv(index=False).encode(), "text/csv")},
    )
    assert ref.status_code == 201, ref.text
    return pid


def test_delayed_labels_snapshot_and_degraded_comparison(client: TestClient) -> None:
    pid = _setup_project(client)
    rng = np.random.default_rng(10)

    # Batch whose predictions are badly biased; ground truth arrives later.
    batch_frame = _frame(rng, pred_bias=5.0)
    upload = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("batch.csv", batch_frame.to_csv(index=False).encode(), "text/csv")},
    )
    assert upload.status_code == 201, upload.text
    batch_id = upload.json()["batch_id"]

    # Before labels: comparison must refuse to judge.
    before = client.get(f"/api/v1/projects/{pid}/performance/comparison").json()
    assert before["status"] == "insufficient_labels"

    labels = pd.DataFrame(
        {
            "row_key": batch_frame["row_key"],
            "label": batch_frame["target"].round(6),
        }
    )
    # One bogus row to exercise unmatched counting.
    labels = pd.concat(
        [labels, pd.DataFrame({"row_key": ["ghost"], "label": [0.0]})], ignore_index=True
    )
    submitted = client.post(
        f"/api/v1/projects/{pid}/performance/labels",
        data={"batch_id": str(batch_id)},
        files={"file": ("labels.csv", labels.to_csv(index=False).encode(), "text/csv")},
    )
    assert submitted.status_code == 201, submitted.text
    body = submitted.json()
    assert body["matched"] == len(batch_frame)
    assert body["unmatched"] == 1
    assert body["snapshots_created"] == 1

    snapshots = client.get(f"/api/v1/projects/{pid}/performance").json()
    assert len(snapshots) == 1
    snap = snapshots[0]
    assert snap["n_labeled"] == len(batch_frame)
    assert snap["label_coverage"] == pytest.approx(1.0)
    assert snap["metrics"]["rmse"] > 4.0  # biased predictions vs true labels

    comparison = client.get(f"/api/v1/projects/{pid}/performance/comparison").json()
    assert comparison["status"] == "degraded", comparison
    assert comparison["deltas"]["rmse"]["ci_low"] > 0
    assert comparison["baseline"]["n_labeled"] >= 30
    assert comparison["current"]["label_coverage"] == pytest.approx(1.0)


def test_labels_missing_columns_rejected(client: TestClient) -> None:
    pid = _setup_project(client)
    bad = pd.DataFrame({"foo": [1], "bar": [2]})
    resp = client.post(
        f"/api/v1/projects/{pid}/performance/labels",
        data={"batch_id": "1"},
        files={"file": ("labels.csv", bad.to_csv(index=False).encode(), "text/csv")},
    )
    assert resp.status_code == 422
