## Summary
Prep PyPI publication: manual trusted-publishing workflow + owner setup docs. Nothing publishes automatically.

## What changed
- `.github/workflows/publish.yml`: `workflow_dispatch` only; builds sdist+wheel; publishes via OIDC trusted publishing (`pypa/gh-action-pypi-publish`), environment `pypi`. No tokens/secrets involved.
- `docs/PUBLISHING.md`: exact one-time owner steps (PyPI account, pending trusted publisher with the literal field values for this repo/workflow, GitHub `pypi` environment, first manual run).
- ROADMAP PyPI bullet updated to workflow-ready status.

## How I verified
- Local build: `python -m build` → `modeldriftwatch-0.2.0` sdist + wheel; `twine check dist/*` PASSED both; wheel inspected — contains `app` + `client` packages and `modeldriftwatch = client.cli:main` entry point.
- PyPI name rechecked 2026-12-12: `modeldriftwatch` → HTTP 404 (unregistered).
- Workflow YAML parses. Actual publish runs only after owner setup + manual dispatch.

## Risks
First publish depends on owner completing the pending-publisher registration exactly as documented; a name grab between check and publish would fail the run honestly (no silent fallback name).

## Follow-ups (owner)
Follow docs/PUBLISHING.md (~5 min), then Actions → Publish to PyPI → Run workflow.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
