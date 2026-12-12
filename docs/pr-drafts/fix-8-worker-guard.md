## Summary
Mitigates issue #8 per its own suggested option: detect multi-worker deploys, warn at startup, and refuse stream starts instead of silently diverging.

## What changed
- `Settings.detected_worker_count()` reads `WEB_CONCURRENCY` / `UVICORN_WORKERS` / `GUNICORN_WORKERS` / `WORKERS`; new `DRIFTWATCH_REQUIRE_SINGLE_WORKER` (default true) and `DRIFTWATCH_EXPECTED_WORKERS` (default 1) settings, documented in `.env.example`.
- Lifespan logs a loud warning when detected != expected workers.
- `POST /stream/start` returns 503 under detected multi-worker layouts unless the operator explicitly sets `DRIFTWATCH_REQUIRE_SINGLE_WORKER=false`.
- README/ROADMAP updated honestly: guard implemented, shared-store redesign remains future work.

## How I verified
- Unit tests: worker detection from env (unset→1, `WEB_CONCURRENCY=4`→4/multiworker, non-numeric falls through to next var).
- Integration test: with `WEB_CONCURRENCY=4`, stream start returns 503 with the single-worker message; existing streaming tests (single-worker default) still pass.
- `ruff check .` clean; `mypy app` clean. Full suite + coverage on PR CI.

## Risks
Detection is env-based best-effort (a `--workers` flag that sets no env var won't be seen) — documented as such; false positives only when an operator sets those vars while actually running one worker, and the opt-out env var is explicit.

## Follow-ups
Shared-store stream registry (the real fix) remains future work, noted in ROADMAP.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
