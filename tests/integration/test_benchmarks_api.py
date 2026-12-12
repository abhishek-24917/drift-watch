"""Benchmark results endpoint serves the committed harness output (Phase 9)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.main import create_app


@pytest.fixture()
def client(tmp_path) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path / 'bench.db'}", storage_dir=tmp_path / "storage"
        )
    )
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def test_benchmark_results_available(client: TestClient) -> None:
    resp = client.get("/api/v1/benchmarks/results")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["available"] is True
    assert set(body["detectors"]) == {
        "batch_ks_psi",
        "adwin_temperature",
        "error_adwin",
        "isolation_forest",
    }
    assert body["runs"], "expected per-run benchmark records"
    assert body["config"]["seeds"]
