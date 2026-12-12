"""Example: scheduled pipeline integration with the ModelDriftWatch client.

Run this from a cron job / scheduler (or a notebook cell). It:

1. scores the newest batch with *your* model (replace ``score_batch``),
2. logs the scored batch (reference on first run, current afterwards),
3. prints the recommendation — before labels arrive it can only say
   COLLECT_LABELS / INVESTIGATE, never claim degradation,
4. submits ground-truth labels that arrived late, then re-reads the
   recommendation, which can now escalate on *measured* degradation.

Environment: MODELDRIFTWATCH_URL (default http://localhost:8000),
MODELDRIFTWATCH_API_KEY (needed when the server sets DRIFTWATCH_API_KEY).

    python examples/pipeline_integration.py
"""

from __future__ import annotations

import os

import pandas as pd
from modeldriftwatch.client import ModelDriftWatchClient


def score_batch(frame: pd.DataFrame) -> pd.DataFrame:
    """TODO(you): replace with your real model. Demo rule only."""
    scored = frame.copy()
    scored["prediction"] = scored["temperature"] * 2.0 + 10.0
    return scored


def main() -> None:
    client = ModelDriftWatchClient(
        os.environ.get("MODELDRIFTWATCH_URL", "http://localhost:8000"),
        api_key=os.environ.get("MODELDRIFTWATCH_API_KEY") or None,
    )
    # --- first run: register the reference window -----------------------
    project = client.create_project(
        "pipeline-demo", task_type="regression", description="examples/pipeline_integration.py"
    )
    project_id = project["id"]
    reference = pd.DataFrame(
        {
            "row_key": range(200),
            "temperature": range(200),
            "target": [float(i * 2 + 10) for i in range(200)],
        }
    )
    reference["prediction"] = score_batch(reference)["prediction"]
    client.log_batch(project_id, reference, reference=True)

    # --- scheduled run: score the new batch and log it --------------------
    raw = pd.DataFrame(
        {
            "row_key": range(200, 400),
            "temperature": [i + 80 for i in range(200)],  # shifted inputs
            "target": [float((i + 80) * 2 + 10) for i in range(200)],
        }
    )
    scored = score_batch(raw)
    result = client.log_batch(project_id, scored)
    print("batch:", result)
    print("recommendation before labels:", client.get_recommendation(project_id))

    # --- delayed labels arrive later: submit them -------------------------
    client.submit_labels(
        project_id,
        result["batch_id"],
        raw[["row_key", "target"]].rename(columns={"target": "label"}),
    )
    print("recommendation after labels:", client.get_recommendation(project_id))


if __name__ == "__main__":
    main()
