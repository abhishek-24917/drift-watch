"""Health/readiness smoke tests (Phase 0)."""

from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]


def test_ready_ok_with_db(client: TestClient) -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_ready_503_when_db_unavailable(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from modeldriftwatch.app.config import Settings
    from modeldriftwatch.app.main import create_app

    bad = Settings(database_url=f"sqlite:///{tmp_path / 'missing-dir' / 'x.db'}")
    bad_app = create_app(bad)
    with TestClient(bad_app, raise_server_exceptions=False) as c:
        response = c.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}
    bad_app.state.engine.dispose()


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "http_error"
    assert body["error"]["request_id"]
