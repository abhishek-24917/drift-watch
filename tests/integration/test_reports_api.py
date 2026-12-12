"""Report generation (HTML+JSON), download, scheduled generation (Phase 8)."""

from collections.abc import Iterator

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app
from modeldriftwatch.app.services.reports.scheduler import generate_due_reports


@pytest.fixture()
def env(tmp_path) -> Iterator[dict]:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'reports.db'}",
        storage_dir=tmp_path / "storage",
        allow_model_upload=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        yield {"client": c, "settings": settings, "app": app}
    app.state.engine.dispose()


def _frame(rng: np.random.Generator, n: int = 600, temp_shift: float = 0.0) -> pd.DataFrame:
    temperature = rng.normal(20 + temp_shift, 3, n)
    return pd.DataFrame(
        {
            "row_key": [f"r{i}" for i in range(n)],
            "temperature": temperature,
            "prediction": temperature * 0.5 + 1.0,
            "target": temperature * 0.5 + 1.0 + rng.normal(0, 0.2, n),
        }
    )


@pytest.mark.slow
def test_report_generation_and_download(env) -> None:  # type: ignore[no-untyped-def]
    client: TestClient = env["client"]
    pid = client.post(
        "/api/v1/projects", json={"name": "report-project", "task_type": "regression"}
    ).json()["id"]
    rng = np.random.default_rng(0)
    assert (
        client.post(
            f"/api/v1/projects/{pid}/reference",
            files={"file": ("ref.csv", _frame(rng).to_csv(index=False).encode(), "text/csv")},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/projects/{pid}/batches",
            files={
                "file": (
                    "b.csv",
                    _frame(rng, temp_shift=8.0).to_csv(index=False).encode(),
                    "text/csv",
                )
            },
        ).status_code
        == 201
    )

    created = client.post(f"/api/v1/projects/{pid}/reports", json={})
    assert created.status_code == 201, created.text
    rows = created.json()
    assert {r["format"] for r in rows} == {"html", "json"}
    assert all(r["kind"] == "on_demand" for r in rows)

    html_row = next(r for r in rows if r["format"] == "html")
    html = client.get(f"/api/v1/reports/{html_row['id']}/download?inline=1")
    assert html.status_code == 200
    assert "Executive summary" in html.text
    assert "COLLECT_LABELS" in html.text or "INVESTIGATE" in html.text
    assert "temperature" in html.text
    assert "Evidently cross-check" in html.text

    json_row = next(r for r in rows if r["format"] == "json")
    payload = client.get(f"/api/v1/reports/{json_row['id']}/download").json()
    for section in (
        "executive_summary",
        "four_signals",
        "drifted_features",
        "performance",
        "methodology",
        "reproducibility",
        "evidently_appendix",
    ):
        assert section in payload, section
    assert payload["reproducibility"]["data_hashes"]["batch_content_hash"]
    assert payload["drifted_features"]

    listed = client.get(f"/api/v1/projects/{pid}/reports").json()
    assert len(listed) == 2

    missing = client.get("/api/v1/reports/99999/download")
    assert missing.status_code == 404


@pytest.mark.slow
def test_scheduler_generates_due_once(env) -> None:  # type: ignore[no-untyped-def]
    client: TestClient = env["client"]
    pid = client.post(
        "/api/v1/projects", json={"name": "sched-project", "task_type": "regression"}
    ).json()["id"]
    rng = np.random.default_rng(3)
    client.post(
        f"/api/v1/projects/{pid}/reference",
        files={"file": ("ref.csv", _frame(rng).to_csv(index=False).encode(), "text/csv")},
    )
    client.post(
        f"/api/v1/projects/{pid}/batches",
        files={"file": ("b.csv", _frame(rng).to_csv(index=False).encode(), "text/csv")},
    )
    factory = env["app"].state.session_factory
    assert generate_due_reports(factory, env["settings"]) == 1
    # Second tick: latest run is not newer than the scheduled report -> nothing.
    assert generate_due_reports(factory, env["settings"]) == 0
    scheduled = [
        r for r in client.get(f"/api/v1/projects/{pid}/reports").json() if r["kind"] == "scheduled"
    ]
    assert len(scheduled) == 2
