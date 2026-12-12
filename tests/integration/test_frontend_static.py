"""Frontend is served by the app itself (no build step): shell + modules + CSS ."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app


@pytest.fixture()
def client(tmp_path) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    app = create_app(
        Settings(database_url=f"sqlite:///{tmp_path / 'fe.db'}", storage_dir=tmp_path / "storage")
    )
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def test_spa_shell_served(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "ModelDriftWatch" in resp.text
    assert 'type="module"' in resp.text
    assert "plotly" in resp.text.lower()


def test_static_assets_served(client: TestClient) -> None:
    for path, needle in [
        ("/js/app.js", "renderOverview"),
        ("/js/api.js", "listProjects"),
        ("/js/views/overview.js", "Four signals"),
        ("/js/views/drift.js", "Drift explorer"),
        ("/js/views/performance.js", "Before vs after"),
        ("/js/views/stream.js", "Live stream"),
        ("/css/styles.css", "data-theme"),
    ]:
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert needle in resp.text, path


def test_api_routes_not_shadowed_by_static(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200 and resp.json() == {"status": "ok"}
    projects = client.get("/api/v1/projects")
    assert projects.status_code == 200


def test_report_download_uses_authed_blob_fetch(client: TestClient) -> None:
    api_js = client.get("/js/api.js").text
    assert "downloadReport" in api_js
    assert "resp.blob()" in api_js
    assert "createObjectURL" in api_js
    reports_js = client.get("/js/views/reports.js").text
    assert "api.downloadReport" in reports_js
    assert "/download?inline=1" not in reports_js  # no bare href (would 401 without header)
    shell = client.get("/").text
    assert "Required for writes" in shell
    assert "(if configured)" not in shell
