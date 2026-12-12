## Summary
Prep coverage-badge wiring: CI generates `coverage.xml` and uploads to Codecov only when `CODECOV_TOKEN` secret is configured. No badge added yet.

## What changed
- Test job: pytest now also emits `--cov-report=xml`.
- New upload step (3.12 leg only) using `codecov/codecov-action@v5`, gated on job env `CODECOV_TOKEN` (from repo secrets) being non-empty; `fail_ci_if_error: false` so a missing/broken token never reddens CI.

## How I verified
- Workflow YAML parses; step present in test job.
- PR CI must stay green with no token set (step skipped) — that's the check here.

## Owner follow-up to enable the badge
1. Create/login at codecov.io, add this repo (GitHub app), copy the repo upload token.
2. GitHub repo Settings → Secrets → Actions → add `CODECOV_TOKEN`.
3. After a green run with the upload step executed, a follow-up commit adds the badge (`https://codecov.io/gh/abhishek-24917/modeldriftwatch/graph/badge.svg`) — only once a real coverage value displays.

## Risks
None while token unset (step skipped).

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
