## Summary
PR 4 (packaging/deploy): slim Docker image, SQLite-default Render blueprint, lowered dependency floors with a CI floors job, hardened docker RAM step.

## What changed
- **Slim Docker**: installs `requirements-slim.lock` (`[server,streaming,challengers]`, 44 exact pins vs 94 for `[all]` — Evidently/litestar stack excluded; reports degrade gracefully without it). Size/RAM re-measured by this PR's CI docker job and recorded in a follow-up docs commit before merge.
- **render.yaml**: no longer provisions the 30-day-expiring free Postgres. Defaults to in-container SQLite (`sqlite:////app/data/demo.db`) with seed-on-boot; Postgres remains the documented option in deployment.md (header comments updated accordingly).
- **Dependency floors lowered** to oldest intended versions (e.g. numpy>=2.0, pandas>=2.2, fastapi>=0.110, sqlalchemy>=2.0, alembic>=1.13, lightgbm>=4.5) with major caps kept; ML extras with API-verified surfaces (river/evidently) keep their verified floors.
- **CI floors job**: generates `==floor` constraints from pyproject (core+server+pytest, markers preserved) and smoke-tests health + SDK + client flows at exactly those floors.
- **RAM step hardening**: checks the container is actually running after `docker run` (logs + fail otherwise) and caps the health wait at a 3-minute deadline.

## How I verified
- Local: `ruff check .` clean; bare `mypy` clean (66 files); workflow YAML + both embedded Python heredocs compile.
- Slim lock generated via `pip lock ".[server,streaming,challengers]"` exported to exact pins (evidently absent from lock — checked).
- PR CI is the real test: floors job (oldest versions install + smoke), docker job (slim build + seeded boot + RAM measurement). Deployment numbers updated from its log pre-merge.

## Ambiguity calls
- Slim extras exclude `reports` (Evidently) rather than `challengers` (LightGBM): the demo's stream simulator needs River, challengers are a headline feature, Evidently is appendix-only with graceful degradation.
- Floors are "oldest intended" versions validated by the new CI job, not archaeology — if the job fails, floors get raised to the oldest passing versions in a follow-up commit on this branch.

## Risks
SQLite-default Render demo is ephemeral by design (seed-on-boot restores it; user data does not persist across restarts — documented). Slim image loses Evidently appendix until `[all]` is installed.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
