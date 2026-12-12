"""Challenger run + promote flow against the API (Phase 5)."""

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
        database_url=f"sqlite:///{tmp_path / 'chall.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def _frame(rng: np.random.Generator, n: int, biased: bool) -> pd.DataFrame:
    temperature = rng.normal(20, 3, n)
    humidity = rng.normal(50, 10, n)
    target = 0.5 * temperature + 0.2 * humidity + rng.normal(0, 0.3, n)
    prediction = target + (5.0 if biased else 0.0) + rng.normal(0, 0.3, n)
    return pd.DataFrame(
        {
            "row_key": [f"r{i}" for i in range(n)],
            "temperature": temperature,
            "humidity": humidity,
            "prediction": prediction,
            "target": target,
        }
    )


def test_challenger_run_and_promote(client: TestClient) -> None:
    project = client.post(
        "/api/v1/projects", json={"name": "challenger-project", "task_type": "regression"}
    )
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    rng = np.random.default_rng(0)

    ref = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={
            "file": (
                "ref.csv",
                _frame(rng, 500, biased=False).to_csv(index=False).encode(),
                "text/csv",
            )
        },
    )
    assert ref.status_code == 201, ref.text

    batch = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={
            "file": (
                "batch.csv",
                _frame(rng, 600, biased=True).to_csv(index=False).encode(),
                "text/csv",
            )
        },
    )
    assert batch.status_code == 201, batch.text

    run = client.post(f"/api/v1/projects/{pid}/challengers/run", json={"window_rows": 2000})
    assert run.status_code == 201, run.text
    body = run.json()
    assert body["n_labeled"] >= 600
    by_type = {c["type"]: c for c in body["challengers"]}
    assert set(by_type) == {"river", "lgbm"}
    # Biased champion (RMSE ~5) vs both challengers on the same window.
    assert by_type["lgbm"]["beats_champion"] is True, by_type["lgbm"]
    assert by_type["river"]["vs_champion_delta"] is not None

    snapshots = client.get(f"/api/v1/projects/{pid}/challengers").json()
    assert len(snapshots) == 2

    lgbm_snapshot_id = by_type["lgbm"]["snapshot_id"]
    promoted = client.post(f"/api/v1/projects/{pid}/challengers/{lgbm_snapshot_id}/promote")
    assert promoted.status_code == 201, promoted.text
    promoted_body = promoted.json()
    assert promoted_body["name"] == "promoted-lgbm"
    assert promoted_body["framework"] == "lgbm"
    assert promoted_body["is_active"] is True
    assert promoted_body["artifact_path"]

    # Exactly one active version after promotion: the promoted challenger.
    models = client.get(f"/api/v1/projects/{pid}/models").json()
    actives = [m for m in models if m["is_active"]]
    assert len(actives) == 1 and actives[0]["id"] == promoted_body["id"]


def test_challenger_run_without_labels_is_insufficient(client: TestClient) -> None:
    project = client.post(
        "/api/v1/projects", json={"name": "empty-challengers", "task_type": "regression"}
    )
    pid = project.json()["id"]
    run = client.post(f"/api/v1/projects/{pid}/challengers/run", json={})
    assert run.status_code == 201, run.text
    body = run.json()
    assert body["n_labeled"] == 0
    assert all(c["status"] == "insufficient_labels" for c in body["challengers"])
    assert all(c["beats_champion"] is False for c in body["challengers"])


def test_promote_with_reference_reset(client: TestClient) -> None:
    project = client.post(
        "/api/v1/projects", json={"name": "promote-reset", "task_type": "regression"}
    )
    pid = project.json()["id"]
    rng = np.random.default_rng(4)
    ref = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={
            "file": (
                "ref.csv",
                _frame(rng, 500, biased=False).to_csv(index=False).encode(),
                "text/csv",
            )
        },
    )
    original_ref = ref.json()
    client.post(
        f"/api/v1/projects/{pid}/batches",
        files={
            "file": (
                "b.csv",
                _frame(rng, 600, biased=True).to_csv(index=False).encode(),
                "text/csv",
            )
        },
    )
    run = client.post(f"/api/v1/projects/{pid}/challengers/run", json={"window_rows": 2000})
    assert run.status_code == 201, run.text
    snapshot_id = run.json()["challengers"][0]["snapshot_id"]
    if not run.json()["challengers"][0].get("snapshot_id"):
        snapshot_id = client.get(f"/api/v1/projects/{pid}/challengers").json()[0]["id"]

    promoted = client.post(
        f"/api/v1/projects/{pid}/challengers/{snapshot_id}/promote?reset_reference=true"
    )
    assert promoted.status_code == 201, promoted.text
    current_ref = client.get(f"/api/v1/projects/{pid}/reference").json()
    assert current_ref is not None
    assert current_ref["id"] != original_ref["id"]


def test_challengers_use_categorical_features(client: TestClient) -> None:
    """Issue #9: categorical features are one-hot encoded into the challenger
    dataset instead of being dropped."""
    from modeldriftwatch.app.services.incremental.dataset import collect_labeled_dataset

    project = client.post(
        "/api/v1/projects", json={"name": "challenger-cats", "task_type": "regression"}
    )
    pid = project.json()["id"]
    rng = np.random.default_rng(3)

    def cat_frame(n: int) -> pd.DataFrame:
        temperature = rng.normal(20, 3, n)
        region = rng.choice(["north", "south"], size=n)
        target = 0.5 * temperature + np.where(region == "north", 4.0, 0.0) + rng.normal(0, 0.3, n)
        return pd.DataFrame(
            {
                "row_key": [f"r{i}" for i in range(n)],
                "temperature": temperature,
                "region": region,
                "prediction": target + rng.normal(0, 0.3, n),
                "target": target,
            }
        )

    ref = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("ref.csv", cat_frame(400).to_csv(index=False).encode(), "text/csv")},
    )
    assert ref.status_code == 201, ref.text
    batch = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("b.csv", cat_frame(400).to_csv(index=False).encode(), "text/csv")},
    )
    assert batch.status_code == 201, batch.text

    session_factory = client.app.state.session_factory  # type: ignore[attr-defined]
    session = session_factory()
    try:
        dataset = collect_labeled_dataset(session, pid)
    finally:
        session.close()
    assert "temperature" in dataset.features.columns
    assert "region_north" in dataset.features.columns
    assert "region_south" in dataset.features.columns
    assert set(dataset.features["region_north"].unique()) <= {0.0, 1.0}
    assert int(dataset.features["region_north"].sum()) > 0

    run = client.post(f"/api/v1/projects/{pid}/challengers/run", json={})
    assert run.status_code == 201, run.text
    assert run.json()["n_labeled"] > 0
