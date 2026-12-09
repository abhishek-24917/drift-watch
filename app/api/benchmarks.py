"""Benchmark results endpoint (Phase 9): serves benchmarks/results/summary.json."""

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter

router = APIRouter(tags=["benchmarks"])

_SUMMARY_PATH = Path(__file__).resolve().parents[2] / "benchmarks" / "results" / "summary.json"


@router.get("/benchmarks/results")
def benchmark_results() -> dict[str, Any]:
    if not _SUMMARY_PATH.exists():
        return {
            "available": False,
            "message": "No benchmark results yet. Run `make benchmark` to generate them.",
        }
    try:
        payload = json.loads(_SUMMARY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"available": False, "message": f"Benchmark results unreadable: {exc}"}
    return {"available": True, **payload}
