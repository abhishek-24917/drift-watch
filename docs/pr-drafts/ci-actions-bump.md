## Summary
Two follow-ups: bump CI actions to v7 (removes the Node 20 deprecation warning) and record the measured Docker image size.

## What changed
- `.github/workflows/ci.yml`: `actions/checkout@v4` → `@v7`, `actions/setup-python@v5` → `@v7` (latest majors verified via the GitHub API: checkout v7.0.1, setup-python v7.1.0).
- `docs/deployment.md`: Docker image size recorded as **1.53 GB**, measured by the CI docker-build job on run 48779538521. Peak RAM remains unmeasured — issue #11 stays open for that half.

## How I verified
- Workflow YAML parses (3 jobs); `ruff check .` clean.
- Image size taken from the actual CI log line `modeldriftwatch:ci 1.53GB`, not estimated.
- PR CI is the check for the action bumps.

## Risks
Major action bumps can change runner behavior; PR CI must pass before merge.

## Follow-ups
Issue #11: measure peak RAM under load in Docker.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
