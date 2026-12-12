"""Phase 2 end-to-end (API level): project → model-less reference → batches → drift runs."""

import io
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
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def _csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode()


def _make_frame(rng: np.random.Generator, n: int = 1000, temp_shift: float = 0.0) -> pd.DataFrame:
    temperature = rng.normal(20 + temp_shift, 3, n)
    return pd.DataFrame(
        {
            "row_key": [f"r{i}" for i in range(n)],
            "temperature": temperature,
            "region": rng.choice(["N", "S"], n),
            "prediction": temperature * 0.5 + 1.0,
            "target": temperature * 0.5 + 1.0 + rng.normal(0, 0.5, n),
        }
    )


def _create_project(client: TestClient, name: str = "electricity") -> int:
    resp = client.post("/api/v1/projects", json={"name": name, "task_type": "regression"})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


def test_reference_then_stationary_and_shifted_batches(client: TestClient) -> None:
    pid = _create_project(client)
    rng = np.random.default_rng(0)
    reference = _make_frame(rng)

    resp = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("reference.csv", _csv_bytes(reference), "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["row_count"] == 1000
    assert body["has_isolation_forest"] is True

    models = client.get(f"/api/v1/projects/{pid}/models").json()
    assert len(models) == 1 and models[0]["artifact_path"] is None  # model-less
    schema = models[0]["feature_schema"]
    assert schema["prediction"] == "prediction"
    assert schema["target"] == "target"
    assert schema["temperature"] == "numerical"
    importance = models[0]["feature_importance"]
    assert importance["method"].startswith("random_forest")
    assert sum(importance["weights"].values()) == pytest.approx(1.0, abs=1e-6)

    stationary = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("batch.csv", _csv_bytes(_make_frame(rng)), "text/csv")},
    )
    assert stationary.status_code == 201, stationary.text
    assert stationary.json()["dataset_drift"] is False

    shifted = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("batch.csv", _csv_bytes(_make_frame(rng, temp_shift=8.0)), "text/csv")},
    )
    assert shifted.status_code == 201, shifted.text
    shifted_body = shifted.json()
    assert shifted_body["dataset_drift"] is True
    assert shifted_body["multivariate_anomaly_rate"] is not None

    run_id = shifted_body["drift_run_id"]
    detail = client.get(f"/api/v1/drift/runs/{run_id}")
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    by_feature = {f["feature"]: f for f in detail_body["features"]}
    assert by_feature["temperature"]["drifted"] is True
    assert by_feature["temperature"]["psi"] > 0.25
    assert detail_body["prediction_drift"] is not None
    assert detail_body["prediction_drift"]["features"][0]["drifted"] is True

    dist = client.get(f"/api/v1/drift/runs/{run_id}/features/temperature")
    assert dist.status_code == 200, dist.text
    dist_body = dist.json()
    assert dist_body["kind"] == "numeric"
    assert sum(dist_body["reference"]) == pytest.approx(1.0, abs=1e-6)
    assert sum(dist_body["current"]) == pytest.approx(1.0, abs=1e-6)

    runs = client.get(f"/api/v1/projects/{pid}/drift/runs").json()
    assert len(runs) == 2

    missing_col = reference.drop(columns=["temperature"])
    bad = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("batch.csv", _csv_bytes(missing_col), "text/csv")},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "http_error"


def test_batch_before_reference_conflict_and_bad_extension(client: TestClient) -> None:
    pid = _create_project(client, name="empty-project")
    frame = _make_frame(np.random.default_rng(1), n=100)
    resp = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("batch.csv", _csv_bytes(frame), "text/csv")},
    )
    assert resp.status_code == 409

    resp2 = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("reference.txt", b"not a csv", "text/plain")},
    )
    assert resp2.status_code == 422


def test_parquet_reference_upload(client: TestClient) -> None:
    pid = _create_project(client, name="parquet-project")
    frame = _make_frame(np.random.default_rng(2), n=500)
    buf = io.BytesIO()
    frame.to_parquet(buf, index=False)
    resp = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("reference.parquet", buf.getvalue(), "application/octet-stream")},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["row_count"] == 500


def test_model_file_upload_gated_off(client: TestClient) -> None:
    pid = _create_project(client, name="gated-project")
    resp = client.post(
        f"/api/v1/projects/{pid}/models",
        data={"name": "champion", "version": "1"},
        files={"file": ("model.pkl", b"fake-pickle-bytes", "application/octet-stream")},
    )
    assert resp.status_code == 403
    assert "pickle" in resp.json()["error"]["message"]


def test_model_less_registration_without_file(client: TestClient) -> None:
    pid = _create_project(client, name="modelless-project")
    resp = client.post(
        f"/api/v1/projects/{pid}/models",
        data={
            "name": "external-model",
            "version": "3",
            "feature_schema": '{"temperature": "numerical", "prediction": "prediction"}',
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["artifact_path"] is None
    assert resp.json()["feature_schema"]["temperature"] == "numerical"


def test_api_key_enforced_when_configured(tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'auth.db'}",
        storage_dir=tmp_path / "storage",
        api_key="s3cret",
        auth_disabled=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        denied = c.post("/api/v1/projects", json={"name": "nope"})
        assert denied.status_code == 401
        allowed = c.post("/api/v1/projects", json={"name": "yes"}, headers={"X-API-Key": "s3cret"})
        assert allowed.status_code == 201
    app.state.engine.dispose()


def test_writes_fail_closed_without_key_or_explicit_opt_out(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # No key configured + no explicit opt-out: mutating routes reject (401).
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'closed.db'}",
        storage_dir=tmp_path / "storage",
        api_key="",
        auth_disabled=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        denied = c.post("/api/v1/projects", json={"name": "nope"})
        assert denied.status_code == 401
        assert "not configured" in denied.json()["error"]["message"]
        # Reads stay available.
        assert c.get("/api/v1/projects").status_code == 200
    app.state.engine.dispose()

    # Explicit local-dev opt-out re-opens writes deliberately.
    settings_open = Settings(
        database_url=f"sqlite:///{tmp_path / 'open.db'}",
        storage_dir=tmp_path / "storage",
        api_key="",
        auth_disabled=True,
    )
    app_open = create_app(settings_open)
    Base.metadata.create_all(app_open.state.engine)
    with TestClient(app_open) as c:
        allowed = c.post("/api/v1/projects", json={"name": "yes"})
        assert allowed.status_code == 201
    app_open.state.engine.dispose()


def test_async_batch_upload_queues_and_completes(client: TestClient) -> None:
    pid = _create_project(client, name="async-batch-project")
    rng = np.random.default_rng(11)
    client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("ref.csv", _csv_bytes(_make_frame(rng)), "text/csv")},
    )

    # Sync default unchanged: completed inline with a drift run id.
    sync = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("b.csv", _csv_bytes(_make_frame(rng, temp_shift=6.0)), "text/csv")},
    )
    assert sync.status_code == 201, sync.text
    assert sync.json()["status"] == "completed"
    assert sync.json()["drift_run_id"] is not None

    # Async: accepted as pending; background job completes it (TestClient
    # executes background tasks after the response).
    queued = client.post(
        f"/api/v1/projects/{pid}/batches?async=true",
        files={"file": ("b2.csv", _csv_bytes(_make_frame(rng, temp_shift=6.0)), "text/csv")},
    )
    assert queued.status_code == 201, queued.text
    body = queued.json()
    assert body["status"] == "pending"
    assert body["drift_run_id"] is None

    fetched = client.get(f"/api/v1/projects/{pid}/batches/{body['batch_id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["status"] == "completed"

    runs = client.get(f"/api/v1/projects/{pid}/drift/runs").json()
    assert any(r["batch_id"] == body["batch_id"] for r in runs)

    # Cross-project single-batch fetch is a 404.
    other = _create_project(client, name="async-other")
    missing = client.get(f"/api/v1/projects/{other}/batches/{body['batch_id']}")
    assert missing.status_code == 404


def test_rebaseline_from_batch_with_delayed_labels(client: TestClient) -> None:
    pid = _create_project(client, name="rebaseline-project")
    rng = np.random.default_rng(21)
    ref = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("ref.csv", _csv_bytes(_make_frame(rng)), "text/csv")},
    )
    assert ref.status_code == 201, ref.text
    original_ref_id = ref.json()["id"]

    # Batch scored WITHOUT target in its parquet; labels arrive delayed via DB.
    scored = _make_frame(rng, temp_shift=4.0)
    batch = client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("b.csv", _csv_bytes(scored.drop(columns=["target"])), "text/csv")},
    )
    assert batch.status_code == 201, batch.text
    labels = scored[["row_key", "target"]].rename(columns={"target": "label"})
    submitted = client.post(
        f"/api/v1/projects/{pid}/performance/labels",
        files={"file": ("labels.csv", _csv_bytes(labels), "text/csv")},
        data={"batch_id": str(batch.json()["batch_id"])},
    )
    assert submitted.status_code == 201, submitted.text

    rebaselined = client.post(
        f"/api/v1/projects/{pid}/reference/from-batch",
        json={"batch_id": batch.json()["batch_id"]},
    )
    assert rebaselined.status_code == 201, rebaselined.text
    assert rebaselined.json()["id"] != original_ref_id
    current_ref = client.get(f"/api/v1/projects/{pid}/reference").json()
    assert current_ref["id"] == rebaselined.json()["id"]

    # Unknown batch -> 404.
    missing = client.post(f"/api/v1/projects/{pid}/reference/from-batch", json={"batch_id": 999999})
    assert missing.status_code == 404
