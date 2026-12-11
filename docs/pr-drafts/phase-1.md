## Summary
Rename DriftWatch → ModelDriftWatch (chosen by the owner after collision checks) and fill in package metadata.

## What changed
- pyproject: `name = "modeldriftwatch"`, author Abhishek Jha, `[project.urls]` (Homepage/Repository/Issues), keywords, classifiers.
- User-facing rename: README title, UI strings (index.html, JS views, FastAPI title), report template, docs, Makefile/Dockerfile comments, seed script.
- Render: service `modeldriftwatch`, database `modeldriftwatch-db`; Compose project name `modeldriftwatch`.
- Kept intentionally: Python package dir `app`, `DRIFTWATCH_` env prefix, internal DB user/db names, localStorage keys (ADR-011 explains why).
- ADR-011 records the collision check and the manual GitHub-repo-rename steps for the owner (agent did not rename the repo).

## How I verified
- Collision checks 2026-12-11: PyPI `modeldriftwatch` → 404 (free), GitHub name search → 0; driftlens/driftguard/drift-sentinel rejected (PyPI taken).
- `pip install -e . --no-deps` → builds as modeldriftwatch 0.1.0; metadata readable via importlib.metadata.
- `ruff check .` clean; `mypy app` clean; `pytest --cov` → coverage 87.69% (gate 85% reached).
- Docker build: not run (no Docker locally).

## Risks
Existing deployments keep working via the unchanged env prefix. GitHub repo rename is a manual owner step; old URLs redirect.

## Follow-ups
Owner renames the GitHub repo (steps in ADR-011), then updates Homepage URL in pyproject.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
