"""Phase 10 security hardening: headers, path traversal, upload caps."""

from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest
from app.config import Settings
from app.db.models import Base
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def env(tmp_path) -> Iterator[dict]:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'sec.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
        max_upload_mb=1,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield {"client": c, "tmp": tmp_path}
    app.state.engine.dispose()


def test_security_headers(env) -> None:  # type: ignore[no-untyped-def]
    client: TestClient = env["client"]
    resp = client.get("/health")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["X-Request-ID"]


def test_traversal_filename_stays_in_storage(env) -> None:  # type: ignore[no-untyped-def]
    client: TestClient = env["client"]
    pid = client.post("/api/v1/projects", json={"name": "sec-project"}).json()["id"]
    frame = pd.DataFrame({"temperature": [1.0, 2.0, 3.0], "prediction": [0.5, 0.6, 0.7]})
    resp = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("../../evil.csv", frame.to_csv(index=False).encode(), "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    storage = Path(env["tmp"]) / "storage"
    files = [p for p in storage.rglob("*") if p.is_file()]
    assert files and all(str(p).startswith(str(storage)) for p in files)
    assert not (Path(env["tmp"]) / "evil.csv").exists()


def test_oversize_upload_rejected(env) -> None:  # type: ignore[no-untyped-def]
    client: TestClient = env["client"]
    pid = client.post("/api/v1/projects", json={"name": "big-project"}).json()["id"]
    big_csv = ("x," * 100 + "\n" + "1," * 100 + "\n") * 20000  # >1MB
    resp = client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("big.csv", big_csv.encode(), "text/csv")},
    )
    assert resp.status_code == 422
    assert "exceeds" in resp.json()["error"]["message"]
