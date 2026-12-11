## Summary
Phase 0 baseline: measure the existing repo before changing anything, and fix the one repo-wide lint failure.

## What changed
- `docs/baseline.md`: commands, pass/fail, coverage, runtimes (all measured locally 2026-12-11).
- Ruff: exclude `notebooks/` (CI always linted `app tests` only) so `ruff check .` is green.
- Regenerated `benchmarks/results/` by re-running the harness (numbers unchanged; only `generated_at`).

## How I verified
- `python -m pytest --cov` → 102 passed, coverage 87.69%, 67.21s
- `mypy app` → clean (61 files); `ruff check .` → clean after fix; `ruff format --check app tests` → clean
- `python -m benchmarks.run_benchmarks` → 20.7s, results written
- `docker build .` → NOT run: Docker is not installed on this machine (recorded in baseline.md)

## Risks
Low. Lint-scope change only affects notebook cells; benchmark regeneration is timestamp-only.

## Follow-ups
Docker build verification moves to the CI Docker job (Phase 7).

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
