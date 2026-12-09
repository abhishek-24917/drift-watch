"""Test fixtures: app wired to a throwaway SQLite DB (Postgres exercised in CI/compose)."""

from collections.abc import Iterator

import pytest
from app.config import Settings
from app.db.models import Base
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    db_file = tmp_path / "test.db"
    settings = Settings(database_url=f"sqlite:///{db_file}", allow_model_upload=False)
    test_app = create_app(settings)
    engine = test_app.state.engine
    Base.metadata.create_all(engine)
    with TestClient(test_app) as c:
        yield c
    Base.metadata.drop_all(engine)
    engine.dispose()
