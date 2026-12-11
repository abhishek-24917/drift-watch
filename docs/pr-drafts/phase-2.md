## Summary
Move river/evidently/lightgbm from hard dependencies to optional extras, with clear missing-extra errors.

## What changed
- pyproject extras: `[streaming]` river, `[reports]` evidently, `[challengers]` river+lightgbm, `[all]` all three. Dockerfile installs `.[all]`.
- `app/optional.py`: `OptionalDependencyError` with the exact install command; global handler → HTTP 503 `optional_dependency_missing`.
- Adapters (river/evidently) and the LightGBM challenger wrap their lazy imports.
- `docs/deployment.md`: honest footprint notes (see verification); ADR-012.

## How I verified
- New `tests/unit/test_optional_deps.py`: subprocess blocks all three libs, then runs project→reference→batch→recommendation and asserts simulate returns 503 with the install hint; adapter errors contain the right extra name.
- Real base-only venv (`pip install -e .` only): `find_spec` → river/evidently/lightgbm all None; optional-deps tests pass there too.
- Full suite: `ruff check .` clean, `ruff format --check app tests` clean, `mypy app` clean, `pytest --cov` → 87.75% (gate 85).
- Docker image size / peak RAM: NOT measured (no Docker locally) — recorded as TODO in docs/deployment.md; local idle RSS proxy ~215 MB (base install, process tree).

## Risks
Deployments that relied on hard deps must now install `.[all]` (Docker does). Users importing optional features get an explicit 503 instead of a 500.

## Follow-ups
Measure Docker image size and loaded peak RAM where Docker exists; CI base-install job (Phase 7).

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
