"""SQLite fallback mode: data survives an app restart on the same file."""

from collections.abc import Iterator

from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app


def _client_for(db_file) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    settings = Settings(database_url=f"sqlite:///{db_file}", storage_dir=db_file.parent / "store")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as client:
        yield client
    app.state.engine.dispose()


def test_sqlite_file_persists_across_restarts(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db_file = tmp_path / "demo.db"
    first = next(_client_for(db_file))
    with first:
        created = first.post(
            "/api/v1/projects", json={"name": "sqlite-demo", "task_type": "regression"}
        )
        assert created.status_code == 201
        pid = created.json()["id"]

    second = next(_client_for(db_file))
    with second:
        fetched = second.get(f"/api/v1/projects/{pid}")
        assert fetched.status_code == 200
        assert fetched.json()["name"] == "sqlite-demo"
        names = [p["name"] for p in second.get("/api/v1/projects").json()]
        assert "sqlite-demo" in names
