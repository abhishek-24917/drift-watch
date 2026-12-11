## Summary
CI matrix/base-install/Docker jobs, rewritten README, CHANGELOG (v0.2.0-ready), and a ROADMAP with tracked limitations.

## What changed
- CI: matrix Python 3.11/3.12/3.13 (Postgres service kept, installs `.[dev,all]`), `ruff check .`, base-install job (asserts river/evidently/lightgbm absent, runs import-blocked core tests), Docker build job that also prints image size. Badges added in README: CI (real workflow badge) and MIT license only — no coverage badge (no service wired).
- README: pitch → why (drift ≠ degradation, 4 signals) → screenshots → live-demo placeholders → 3-minute quickstart → SDK/CLI → architecture → features & honest limitations → benchmark table (copied from `benchmarks/results/summary.json`) → case-study summary → security → deployment → structure → dev guide → "How this was built" with `<ME: ...>` placeholders (nothing written on the owner's behalf) → roadmap/contributing/license.
- `CHANGELOG.md` (Unreleased, tag-ready for v0.2.0) and `docs/ROADMAP.md`.
- GitHub issues created for known limitations: #8 single-process stream/scheduler, #9 numeric-only challengers, #10 RETRAIN threshold (Elec2), #11 unmeasured Docker footprint.

## How I verified
- CI YAML parses (3 jobs: test/base-install/docker-build).
- `ruff check .` clean; format clean (98 files); `mypy app` clean; `pytest --cov` → 87.93% (gate 85).
- Docker build job cannot run locally (no Docker) — it will run in CI; image size remains unmeasured here and is issue #11, not a claimed number.
- Benchmark numbers in README copied from saved `benchmarks/results/summary.json` (regenerated in Phase 0).

## Risks
Matrix legs for 3.11/3.12 could not be run locally (only 3.13.7 here); CI will surface any wheel issues with fail-fast off.

## Follow-ups
Owner: rename GitHub repo, fill `<LIVE_URL>`/`<DEMO_GIF>` and `<ME: ...>` placeholders, create v0.2.0 tag.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
