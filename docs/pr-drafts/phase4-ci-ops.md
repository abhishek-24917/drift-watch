## Summary
Phase 4 (CI/ops): restricted triggers, SHA-pinned actions, pip-audit (found + fixed a real vuln), lint/mypy alignment, visible keep-alive failures, Dependabot.

## What changed
- **Triggers**: push restricted to `main` (+ `pull_request`).
- **Actions pinned by SHA**: checkout/setup-python v7, codecov-action v5 (full SHAs resolved via the GitHub API, version comments kept).
- **Dead step removed**: the `alembic upgrade` step's `|| true` URL-probe line deleted; the real migration check remains.
- **pip-audit**: new failing step in the test job — and it immediately earned its keep: `pyarrow 21.0.0` PYSEC-2026-113 (fix 23.0.1). Bound bumped `>=23.0.1,<24`, lock pin updated, audit clean locally, parquet paths re-tested.
- **Lint/mypy parity**: `make lint` == CI (`ruff check .` + format check on `modeldriftwatch tests examples`); `make typecheck` == CI (`mypy` via pyproject `files`, now including `modeldriftwatch/client` — 8 strict errors in the client fixed with casts/Any annotation, no ignores added).
- **Keep-alive**: hits `/ready` (DB-checked) instead of `/health`, exits 1 visibly after retries instead of masking failure; `/health` documented as liveness-only (no DB) in `docs/deployment.md` (Render 30-day expiry + external Postgres options were already documented there).
- **Dependabot**: weekly github-actions + pip + docker, capped open PRs.
- Coverage badge already live (86% verified) — token present, badge retained.

## How I verified
- Local: `ruff format --check modeldriftwatch tests examples` clean, `ruff check .` clean, bare `mypy` clean (66 files incl. client), full pytest exit 0 coverage 87.83%.
- `pip-audit` locally: clean after pyarrow bump (one stale local dist-info skip, absent in fresh CI envs).
- Workflow YAML parses; PR CI is the check for the audit step in a fresh env.

## Ambiguity calls
- pip-audit is a hard-failing step (not continue-on-error) per its purpose; if a future transitive vuln appears it will (correctly) redden CI until bumped.
- Required-status-checks ruleset from earlier already covers main; triggers restriction complements it.

## Risks
SHA pinning means Dependabot (now configured) proposes version bumps as PRs — expected maintenance flow.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
