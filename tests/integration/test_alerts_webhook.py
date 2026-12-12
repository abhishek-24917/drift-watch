"""End-to-end: degraded batch escalates the recommendation and fires the webhook."""

from collections.abc import Iterator

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app


@pytest.fixture()
def webhook_client(tmp_path, monkeypatch) -> Iterator[tuple[TestClient, list[dict]]]:  # type: ignore[no-untyped-def]
    sent: list[dict] = []

    def fake_send(
        url: str, body: bytes, headers: dict[str, str], timeout: float, **_kw: object
    ) -> int:
        import json

        sent.append({"payload": json.loads(body), "headers": headers})
        return 200

    monkeypatch.setattr("modeldriftwatch.app.services.alerts.webhook._send_once", fake_send)
    # Public-IP DNS stub so the SSRF guard accepts the example host.
    monkeypatch.setattr(
        "modeldriftwatch.app.services.alerts.webhook._resolve_ips",
        lambda host, port: ["93.184.216.34"],
    )
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'a.db'}",
        storage_dir=tmp_path / "store",
        webhook_url="https://hooks.example.test/alert",
        webhook_signing_secret="test-secret",
        webhook_retry_backoff_seconds=0,
        webhook_background_dispatch=False,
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

    def fake_send(
        url: str, body: bytes, headers: dict[str, str], timeout: float, **_kw: object
    ) -> int:
        import json

        sent.append({"url": url, "payload": json.loads(body), "headers": headers})
        return 200

    monkeypatch.setattr("modeldriftwatch.app.services.alerts.webhook._send_once", fake_send)
    # Public-IP DNS stub so the SSRF guard accepts the example host.
    monkeypatch.setattr(
        "modeldriftwatch.app.services.alerts.webhook._resolve_ips",
        lambda host, port: ["127.0.0.1"] if host == "127.0.0.1" else ["93.184.216.34"],
    )
    # No global webhook URL; signing secret is env-only (global).
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'pp.db'}",
        storage_dir=tmp_path / "store",
        webhook_signing_secret="global-secret",
        webhook_retry_backoff_seconds=0,
        webhook_background_dispatch=False,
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
            json={"url": "https://project-hooks.example.test/pp", "enabled": True},
        )
        assert put.status_code == 200, put.text
        body = put.json()
        # Host only — never the full URL, never a secret preview.
        assert body["host"] == "project-hooks.example.test"
        assert "url" not in body
        assert body["has_secret"] is True
        assert "/pp" not in put.text

        # Per-project secrets are rejected outright (env-only by design).
        with_secret = client.put(
            f"/api/v1/projects/{pid}/webhook-config",
            json={"url": "https://project-hooks.example.test/pp", "signing_secret": "x"},
        )
        assert with_secret.status_code == 422

        # SSRF guard at PUT time: loopback literal rejected.
        ssrf = client.put(
            f"/api/v1/projects/{pid}/webhook-config",
            json={"url": "https://127.0.0.1:8443/hook", "enabled": True},
        )
        assert ssrf.status_code == 422, ssrf.text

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

        from modeldriftwatch.app.services.alerts.webhook import sign_body

        sig = sent[0]["headers"]["X-ModelDriftWatch-Signature"]
        assert sig == sign_body(_json.dumps(sent[0]["payload"]).encode(), "global-secret")

        deleted = client.delete(f"/api/v1/projects/{pid}/webhook-config")
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/projects/{pid}/webhook-config").json() is None
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_webhook_config_read_requires_api_key(tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'authpp.db'}",
        storage_dir=tmp_path / "store",
        api_key="cfg-secret",
        auth_disabled=False,
        allow_model_upload=False,
    )
    app = create_app(settings)
    engine = app.state.engine
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "auth-hook", "task_type": "regression"},
            headers={"X-API-Key": "cfg-secret"},
        ).json()["id"]
        denied = client.get(f"/api/v1/projects/{pid}/webhook-config")
        assert denied.status_code == 401
        allowed = client.get(
            f"/api/v1/projects/{pid}/webhook-config", headers={"X-API-Key": "cfg-secret"}
        )
        assert allowed.status_code == 200
        assert allowed.json() is None
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_webhook_dispatch_runs_in_background_by_default(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import time

    def fake_send(
        url: str, body: bytes, headers: dict[str, str], timeout: float, **_kw: object
    ) -> int:
        return 200

    monkeypatch.setattr("modeldriftwatch.app.services.alerts.webhook._send_once", fake_send)
    monkeypatch.setattr(
        "modeldriftwatch.app.services.alerts.webhook._resolve_ips",
        lambda host, port: ["93.184.216.34"],
    )
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'bg.db'}",
        storage_dir=tmp_path / "store",
        webhook_url="https://hooks.example.test/alert",
        webhook_retry_backoff_seconds=0,
        webhook_background_dispatch=True,
        allow_model_upload=False,
    )
    app = create_app(settings)
    engine = app.state.engine
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "bg-hook", "task_type": "regression"}
        ).json()["id"]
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
        labels = current[["row_key"]].copy()
        labels["label"] = current["target"] + 200.0
        client.post(
            f"/api/v1/projects/{pid}/performance/labels",
            files={"file": ("labels.csv", labels.to_csv(index=False).encode(), "text/csv")},
            data={"batch_id": str(batch["batch_id"])},
        )
        evaluated = client.post(f"/api/v1/projects/{pid}/recommendation/evaluate")
        assert evaluated.status_code == 201, evaluated.text
        # Background thread delivers asynchronously: poll until the event lands.
        deadline = time.time() + 15
        sent_alerts = []
        while time.time() < deadline:
            alerts = client.get(f"/api/v1/projects/{pid}/alerts?limit=100").json()
            sent_alerts = [a for a in alerts if a["channel"] == "webhook" and a["status"] == "sent"]
            if sent_alerts:
                break
            time.sleep(0.5)
        assert sent_alerts, "background webhook delivery never landed"
    Base.metadata.drop_all(engine)
    engine.dispose()
