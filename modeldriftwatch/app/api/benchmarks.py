"""Benchmark results endpoint (Phase 9): serves benchmarks/results/summary.json."""

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter

router = APIRouter(tags=["benchmarks"])


def _find_summary() -> Path | None:
    """Locate benchmarks/results/summary.json in checkout or Docker layouts."""
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "benchmarks" / "results" / "summary.json",  # repo checkout
        Path.cwd() / "benchmarks" / "results" / "summary.json",  # Docker WORKDIR /app
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


@router.get("/benchmarks/results")
def benchmark_results() -> dict[str, Any]:
    summary_path = _find_summary()
    if summary_path is None:
        return {
            "available": False,
            "message": "No benchmark results yet. Run `make benchmark` to generate them.",
        }
    try:
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"available": False, "message": f"Benchmark results unreadable: {exc}"}
    return {"available": True, **payload}
