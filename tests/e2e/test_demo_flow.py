"""End-to-end smoke: create → reference → drifted batch → labels → RETRAIN + report (Phase 10)."""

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
        database_url=f"sqlite:///{tmp_path / 'e2e.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def _frame(
    rng: np.random.Generator, n: int, temp_shift: float = 0.0, pred_bias: float = 0.0
) -> pd.DataFrame:
    temperature = rng.normal(20 + temp_shift, 3, n)
    return pd.DataFrame(
        {
            "row_key": [f"r{i}" for i in range(n)],
            "temperature": temperature,
            "prediction": temperature * 0.5 + 1.0 + pred_bias,
            "target": temperature * 0.5 + 1.0 + rng.normal(0, 0.2, n),
        }
    )


@pytest.mark.slow
def test_demo_flow_retrain_and_report(client: TestClient) -> None:
    rng = np.random.default_rng(7)
    pid = client.post(
        "/api/v1/projects", json={"name": "e2e-demo", "task_type": "regression"}
    ).json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{pid}/reference",
            files={"file": ("ref.csv", _frame(rng, 800).to_csv(index=False).encode(), "text/csv")},
        ).status_code
        == 201
    )

    calm = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("b.csv", _frame(rng, 800).to_csv(index=False).encode(), "text/csv")},
    )
    assert calm.json()["dataset_drift"] is False
    quiet = client.get(f"/api/v1/projects/{pid}/recommendation/latest").json()
    assert quiet["action"] == "NO_ACTION"

    shifted = _frame(rng, 800, temp_shift=8.0, pred_bias=6.0)
    batch = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("b.csv", shifted.to_csv(index=False).encode(), "text/csv")},
    ).json()
    assert batch["dataset_drift"] is True

    # No labels yet: never claim degradation.
    pre = client.get(f"/api/v1/projects/{pid}/recommendation/latest").json()
    assert pre["action"] in {"COLLECT_LABELS", "INVESTIGATE"}

    labels = pd.DataFrame({"row_key": shifted["row_key"], "label": shifted["target"].round(6)})
    assert (
        client.post(
            f"/api/v1/projects/{pid}/performance/labels",
            data={"batch_id": str(batch["batch_id"])},
            files={"file": ("labels.csv", labels.to_csv(index=False).encode(), "text/csv")},
        ).status_code
        == 201
    )

    evaluated = client.post(f"/api/v1/projects/{pid}/recommendation/evaluate").json()
    assert evaluated["action"] == "RETRAIN", evaluated

    reports = client.post(f"/api/v1/projects/{pid}/reports", json={}).json()
    html_row = next(r for r in reports if r["format"] == "html")
    html = client.get(f"/api/v1/reports/{html_row['id']}/download?inline=1")
    assert html.status_code == 200 and "RETRAIN" in html.text

    comparison = client.get(f"/api/v1/projects/{pid}/performance/comparison").json()
    assert comparison["status"] == "degraded"
