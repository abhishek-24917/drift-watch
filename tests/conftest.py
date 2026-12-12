"""Test fixtures: app wired to a throwaway SQLite DB (Postgres exercised in CI/compose)."""

import os
from collections.abc import Iterator

# Tests run with the explicit local-dev auth opt-out (production defaults
# fail closed; tests that exercise auth pass explicit Settings instead).
os.environ.setdefault("DRIFTWATCH_AUTH_DISABLED", "true")

import pytest  # noqa: E402
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app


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
