"""Streaming API: synchronous simulation, async stream + SSE, persisted events (Phase 4)."""

import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app


@pytest.fixture()
def client(tmp_path) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'stream.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def _project(client: TestClient, name: str = "stream-project") -> int:
    resp = client.post("/api/v1/projects", json={"name": name, "task_type": "regression"})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


def test_simulate_sudden_covariate(client: TestClient) -> None:
    pid = _project(client)
    resp = client.post(
        f"/api/v1/projects/{pid}/simulate",
        json={"scenario": "sudden_covariate", "seed": 42, "n_rows": 1200},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["injections"] and body["injections"][0]["index"] == 600
    temp_events = [e for e in body["events"] if e["feature"] == "temperature"]
    assert temp_events, body["events"][:3]
    assert 600 <= temp_events[0]["index"] <= 850

    history = client.get(f"/api/v1/projects/{pid}/stream/events/history").json()
    assert len(history) >= 1
    assert history[0]["detector"] == "adwin"


def test_simulate_concept_drift_without_input_drift(client: TestClient) -> None:
    pid = _project(client, name="concept-project")
    resp = client.post(
        f"/api/v1/projects/{pid}/simulate",
        json={"scenario": "concept_no_input_drift", "seed": 42, "n_rows": 2000},
    )
    assert resp.status_code == 200, resp.text
    events = resp.json()["events"]
    assert any(e["feature"] == "__error__" for e in events)
    assert not any(e["feature"] == "temperature" for e in events)


def test_simulate_unknown_scenario_422(client: TestClient) -> None:
    pid = _project(client, name="bad-scenario-project")
    resp = client.post(f"/api/v1/projects/{pid}/simulate", json={"scenario": "nope", "n_rows": 500})
    assert resp.status_code == 422


def test_stream_start_refused_when_multiworker_detected(client: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # Issue #8: stream state is per-process; refuse starts under detected
    # multi-worker deployments instead of silently diverging.
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    pid = _project(client, name="multiworker-project")
    resp = client.post(
        f"/api/v1/projects/{pid}/stream/start",
        json={"scenario": "stationary", "seed": 1, "n_rows": 100},
    )
    assert resp.status_code == 503, resp.text
    assert "single-worker" in resp.json()["error"]["message"]


def test_async_stream_status_and_sse(client: TestClient) -> None:
    pid = _project(client, name="async-project")
    resp = client.post(
        f"/api/v1/projects/{pid}/stream/start",
        json={"scenario": "sudden_covariate", "seed": 3, "n_rows": 800},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "running"

    deadline = time.time() + 15
    status = {}
    while time.time() < deadline:
        status = client.get(f"/api/v1/projects/{pid}/stream/status").json()
        if status["status"] == "completed":
            break
        time.sleep(0.2)
    assert status["status"] == "completed", status
    assert status["n_events"] >= 1

    sse = client.get(f"/api/v1/projects/{pid}/stream/events")
    assert sse.status_code == 200, sse.text
    assert "text/event-stream" in sse.headers["content-type"]
    assert "event: stream_event" in sse.text
    assert "event: done" in sse.text

    history = client.get(f"/api/v1/projects/{pid}/stream/events/history").json()
    assert len(history) >= 1

    series = client.get(f"/api/v1/projects/{pid}/stream/series")
    assert series.status_code == 200, series.text
    body = series.json()
    assert "temperature" in body["series"]
    assert body["events"] and body["injections"]


def test_stream_pause_resume_stop(client: TestClient) -> None:
    pid = _project(client, name="lifecycle-project")
    started = client.post(
        f"/api/v1/projects/{pid}/stream/start",
        json={"scenario": "stationary", "seed": 1, "n_rows": 2000, "rows_per_second": 50},
    )
    assert started.status_code == 201, started.text
    try:
        paused = client.post(f"/api/v1/projects/{pid}/stream/pause")
        assert paused.status_code == 200, paused.text
        assert paused.json()["status"] == "paused"

        resumed = client.post(f"/api/v1/projects/{pid}/stream/resume")
        assert resumed.status_code == 200, resumed.text

        conflict = client.post(
            f"/api/v1/projects/{pid}/stream/start",
            json={"scenario": "stationary", "seed": 1, "n_rows": 500},
        )
        assert conflict.status_code == 409
    finally:
        stopped = client.post(f"/api/v1/projects/{pid}/stream/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"

    status = client.get(f"/api/v1/projects/{pid}/stream/status").json()
    assert status["status"] == "stopped"
