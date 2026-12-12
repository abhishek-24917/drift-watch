"""Seeded public demo: electricity project with drift + labels + recommendation + report.

Usage:
  python scripts/seed_demo.py              # seed unless a complete demo already exists
  python scripts/seed_demo.py --if-needed  # boot hook: seed only if missing/incomplete files
  python scripts/seed_demo.py --force      # re-upload reference/batches regardless

Runs against the configured DATABASE_URL (migrations must already be applied).
Uses the app's own API via TestClient, so the demo exercises real paths.
On Render's free tier (ephemeral filesystem, 30-day Postgres expiry) the
Docker CMD runs this with --if-needed on every boot: if the demo project's
reference file vanished with the filesystem, fresh uploads restore it.
"""

import argparse
import io
import sys
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modeldriftwatch.app.config import get_settings  # noqa: E402
from modeldriftwatch.app.db.repositories import latest_reference  # noqa: E402
from modeldriftwatch.app.main import create_app  # noqa: E402
from modeldriftwatch.app.services.streaming.simulator import generate_scenario  # noqa: E402

DEMO_NAME = "demo-electricity"


def _demo_frame(scenario: str, seed: int, n_rows: int, pred_bias: float = 0.0) -> pd.DataFrame:
    sim = generate_scenario(scenario, seed=seed, n_rows=n_rows)
    # Temperature-only demo schema: the shifted batch then drifts 1/1 features,
    # so the seeded story (drift + biased predictions + labels) reaches RETRAIN.
    frame = sim.frame.rename(columns={"consumption": "target"}).drop(
        columns=["timestamp", "hour", "dow"]
    )
    if scenario == "sudden_covariate":
        # Take only the post-injection segment so the whole batch is shifted.
        frame = frame.iloc[len(frame) // 2 :].reset_index(drop=True)
    frame.insert(0, "row_key", [f"r{i}" for i in range(len(frame))])
    if pred_bias:
        frame["prediction"] = frame["prediction"] + pred_bias
    return frame


def _csv(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode()


def _find_project(client: TestClient) -> dict | None:
    for project in client.get("/api/v1/projects?limit=100").json():
        if project["name"] == DEMO_NAME:
            return project
    return None


def seed_if_needed(client: TestClient, app) -> bool:  # type: ignore[no-untyped-def]
    """True if a complete demo (project + reference file on disk) already exists."""
    project = _find_project(client)
    if project is None:
        return False
    session = app.state.session_factory()
    try:
        reference = latest_reference(session, int(project["id"]))
        return reference is not None and Path(reference.storage_path).exists()
    finally:
        session.close()


def run_seed(force: bool = False) -> int:
    settings = get_settings()
    app = create_app(settings)
    # When the deployment configures DRIFTWATCH_API_KEY, write endpoints
    # require it — including this seeder's own uploads. Present the
    # configured key as the default header (found via the live Render
    # deploy seeding 0 projects; the CMD's `|| true` had hidden the 403s).
    headers = {"X-API-Key": settings.api_key} if settings.api_key else {}
    with TestClient(app, headers=headers) as client:
        if not force and seed_if_needed(client, app):
            print(f"Demo project '{DEMO_NAME}' already seeded; skipping.")
            return 0

        project = _find_project(client)
        if project is None:
            created = client.post(
                "/api/v1/projects",
                json={
                    "name": DEMO_NAME,
                    "description": "Seeded public demo (simulated electricity data)",
                    "task_type": "regression",
                },
            )
            created.raise_for_status()
            project = created.json()
        pid = int(project["id"])
        print(f"Seeding demo project {pid} ({DEMO_NAME})...")

        reference_frame = _demo_frame("stationary", seed=42, n_rows=3000)
        ref = client.post(
            f"/api/v1/projects/{pid}/reference",
            files={"file": ("reference.csv", _csv(reference_frame), "text/csv")},
        )
        ref.raise_for_status()
        print(
            f"  reference: {ref.json()['row_count']} rows, isolation_forest={ref.json()['has_isolation_forest']}"
        )

        calm = client.post(
            f"/api/v1/projects/{pid}/batches",
            files={
                "file": (
                    "batch_stationary.csv",
                    _csv(_demo_frame("stationary", seed=43, n_rows=1000)),
                    "text/csv",
                )
            },
        )
        calm.raise_for_status()
        print(
            f"  stationary batch -> drift run {calm.json()['drift_run_id']} (dataset_drift={calm.json()['dataset_drift']})"
        )

        shifted_frame = _demo_frame("sudden_covariate", seed=44, n_rows=1500, pred_bias=3.0)
        shifted = client.post(
            f"/api/v1/projects/{pid}/batches",
            files={"file": ("batch_shifted.csv", _csv(shifted_frame), "text/csv")},
        )
        shifted.raise_for_status()
        shift_body = shifted.json()
        print(
            f"  shifted batch -> drift run {shift_body['drift_run_id']} (dataset_drift={shift_body['dataset_drift']})"
        )

        labels = pd.DataFrame(
            {"row_key": shifted_frame["row_key"], "label": shifted_frame["target"].round(6)}
        )
        buf = io.BytesIO(labels.to_csv(index=False).encode())
        submitted = client.post(
            f"/api/v1/projects/{pid}/performance/labels",
            data={"batch_id": str(shift_body["batch_id"])},
            files={"file": ("labels.csv", buf.getvalue(), "text/csv")},
        )
        submitted.raise_for_status()
        print(f"  labels: matched={submitted.json()['matched']}")

        evaluated = client.post(f"/api/v1/projects/{pid}/recommendation/evaluate")
        evaluated.raise_for_status()
        rec = evaluated.json()
        print(
            f"  recommendation: {rec['action']} ({rec['severity']}, confidence {rec['confidence']}) — {rec['summary']}"
        )

        report = client.post(f"/api/v1/projects/{pid}/reports", json={})
        if report.status_code == 201:
            print(f"  report generated: {[r['format'] for r in report.json()]}")
        else:
            print(f"  report generation skipped: {report.text[:200]}")
    print("Demo seed complete.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the ModelDriftWatch public demo")
    parser.add_argument(
        "--if-needed", action="store_true", help="default boot-hook behavior (same as default)"
    )
    parser.add_argument(
        "--force", action="store_true", help="re-upload reference/batches even if seeded"
    )
    args = parser.parse_args()
    raise SystemExit(run_seed(force=args.force))
