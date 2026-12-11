## Summary
Make the demo durable beyond the 30-day-expiring free Postgres, and add a guarded screenshot-regeneration script.

## What changed
- `docs/deployment.md`: Option A SQLite fallback mode (exact commands, single-writer caveat, ephemeral-FS/seed-on-boot note) and Option B external free Postgres (set `DRIFTWATCH_DATABASE_URL`, remove Blueprint db block).
- `render.yaml` + `.env.example`: same options documented inline; no URLs/secrets invented.
- `scripts/screenshots.py`: Playwright-based regeneration of `docs/screenshots/*.jpg` from the seeded demo. Playwright is **not installed here**, so the script exits with install/run instructions and fabricates nothing (verified by running it).
- README: `<LIVE_URL>` and `<DEMO_GIF>` placeholders added for the owner to fill.
- `app/db/session.py` docstring updated (SQLite: tests + demo fallback).

## How I verified
- `tests/integration/test_sqlite_demo.py`: creates a project on a SQLite file, disposes the engine, recreates the app on the same file — project still there.
- `python scripts/screenshots.py` → prints Playwright install instructions, exit 1, no images written.
- `ruff check .` clean; `mypy app` clean; `pytest --cov` → 87.93% (gate 85).
- Docker build: not run (no Docker locally); `docker build` remains TODO for CI/manual.

## Risks
SQLite is single-writer (documented). Screenshot script assumes seeded demo project is first in UI list; documented in its docstring.

## Follow-ups
Owner: deploy durable demo, fill `<LIVE_URL>`/`<DEMO_GIF>`, optionally regenerate screenshots with Playwright installed.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
