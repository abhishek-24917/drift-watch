"""End-to-end: degraded batch escalates the recommendation and fires the webhook."""

from collections.abc import Iterator

import pandas as pd
import pytest
from app.config import Settings
from app.db.models import Base
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def webhook_client(tmp_path, monkeypatch) -> Iterator[tuple[TestClient, list[dict]]]:  # type: ignore[no-untyped-def]
    sent: list[dict] = []

    def fake_send(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
        import json

        sent.append({"payload": json.loads(body), "headers": headers})
        return 200

    monkeypatch.setattr("app.services.alerts.webhook._send_once", fake_send)
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'a.db'}",
        storage_dir=tmp_path / "store",
        webhook_url="https://hooks.example.test/alert",
        webhook_signing_secret="test-secret",
        webhook_retry_backoff_seconds=0,
        allow_model_upload=False,
    )
    app = create_app(settings)
    engine = app.state.engine
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        yield client, sent
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_escalation_fires_webhook_and_persists_event(webhook_client) -> None:  # type: ignore[no-untyped-def]
    client, sent = webhook_client
    pid = client.post(
        "/api/v1/projects", json={"name": "hook-proj", "task_type": "regression"}
    ).json()["id"]
    reference = pd.DataFrame(
        {
            "row_key": range(200),
            "temperature": [float(i) for i in range(200)],
            "prediction": [float(i * 2) for i in range(200)],
            "target": [float(i * 2) for i in range(200)],
        }
    )
    buf = reference.to_csv(index=False).encode()
    assert (
        client.post(
            f"/api/v1/projects/{pid}/reference", files={"file": ("ref.csv", buf, "text/csv")}
        ).status_code
        == 201
    )
    current = reference.copy()
    current["temperature"] = current["temperature"] + 500.0
    buf = current.to_csv(index=False).encode()
    batch = client.post(
        f"/api/v1/projects/{pid}/batches", files={"file": ("cur.csv", buf, "text/csv")}
    ).json()

    # Delayed labels that prove degradation (truth moved +200 vs predictions).
    labels_frame = current[["row_key"]].copy()
    labels_frame["label"] = current["target"] + 200.0
    labels = labels_frame.to_csv(index=False).encode()
    submitted = client.post(
        f"/api/v1/projects/{pid}/performance/labels",
        files={"file": ("labels.csv", labels, "text/csv")},
        data={"batch_id": str(batch["batch_id"])},
    )
    assert submitted.status_code == 201, submitted.text

    evaluated = client.post(f"/api/v1/projects/{pid}/recommendation/evaluate")
    assert evaluated.status_code == 201, evaluated.text
    assert evaluated.json()["action"] in {"INVESTIGATE", "RETRAIN"}

    alerts = client.get(f"/api/v1/projects/{pid}/alerts?limit=100").json()
    webhook_alerts = [a for a in alerts if a["channel"] == "webhook"]
    assert webhook_alerts, alerts
    assert webhook_alerts[0]["status"] == "sent"
    assert webhook_alerts[0]["attempts"] == 1
    assert sent and sent[0]["payload"]["action"] == evaluated.json()["action"]
    assert "X-ModelDriftWatch-Signature" in sent[0]["headers"]


def test_per_project_webhook_config_and_override(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sent: list[dict] = []

    def fake_send(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
        import json

        sent.append({"url": url, "payload": json.loads(body), "headers": headers})
        return 200

    monkeypatch.setattr("app.services.alerts.webhook._send_once", fake_send)
    # No global webhook configured: only the per-project config can fire.
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'pp.db'}",
        storage_dir=tmp_path / "store",
        webhook_retry_backoff_seconds=0,
        allow_model_upload=False,
    )
    app = create_app(settings)
    engine = app.state.engine
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "pp-hook", "task_type": "regression"}
        ).json()["id"]
        assert client.get(f"/api/v1/projects/{pid}/webhook-config").json() is None

        put = client.put(
            f"/api/v1/projects/{pid}/webhook-config",
            json={
                "url": "https://project-hooks.example.test/pp",
                "signing_secret": "proj-secret-1234",
                "enabled": True,
            },
        )
        assert put.status_code == 200, put.text
        body = put.json()
        assert body["has_signing_secret"] is True
        assert body["signing_secret_preview"].endswith("1234")
        assert "proj-secret" not in put.text  # secret never returned in full

        reference = pd.DataFrame(
            {
                "row_key": range(200),
                "temperature": [float(i) for i in range(200)],
                "prediction": [float(i * 2) for i in range(200)],
                "target": [float(i * 2) for i in range(200)],
            }
        )
        client.post(
            f"/api/v1/projects/{pid}/reference",
            files={"file": ("ref.csv", reference.to_csv(index=False).encode(), "text/csv")},
        )
        current = reference.copy()
        current["temperature"] = current["temperature"] + 500.0
        batch = client.post(
            f"/api/v1/projects/{pid}/batches",
            files={"file": ("cur.csv", current.to_csv(index=False).encode(), "text/csv")},
        ).json()
        labels_frame = current[["row_key"]].copy()
        labels_frame["label"] = current["target"] + 200.0
        client.post(
            f"/api/v1/projects/{pid}/performance/labels",
            files={"file": ("labels.csv", labels_frame.to_csv(index=False).encode(), "text/csv")},
            data={"batch_id": str(batch["batch_id"])},
        )
        evaluated = client.post(f"/api/v1/projects/{pid}/recommendation/evaluate")
        assert evaluated.status_code == 201, evaluated.text
        assert evaluated.json()["action"] in {"INVESTIGATE", "RETRAIN"}

        assert sent, "per-project webhook never fired"
        assert sent[0]["url"] == "https://project-hooks.example.test/pp"
        import json as _json

        from app.services.alerts.webhook import sign_body

        sig = sent[0]["headers"]["X-ModelDriftWatch-Signature"]
        assert sig == sign_body(_json.dumps(sent[0]["payload"]).encode(), "proj-secret-1234")

        deleted = client.delete(f"/api/v1/projects/{pid}/webhook-config")
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/projects/{pid}/webhook-config").json() is None
    Base.metadata.drop_all(engine)
    engine.dispose()
