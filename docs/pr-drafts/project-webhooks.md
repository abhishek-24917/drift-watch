## Summary
Per-project webhook URLs/secrets override the global env webhook for escalation alerts.

## What changed
- Migration 0009: `project_webhook_configs` (unique per project, url + optional signing secret + enabled).
- API: `GET/PUT/DELETE /api/v1/projects/{id}/webhook-config` (writes behind X-API-Key; secret returned only as masked preview `••••last4`).
- Engine dispatch: enabled per-project config overrides `DRIFTWATCH_WEBHOOK_*` globals (via effective-settings copy); global-only deployments unchanged.
- Docs: `.env.example`, README feature line, ROADMAP candidate removed.

## How I verified
- New integration test: masked CRUD (secret never in full in responses) + escalation with no global webhook fires to the per-project URL signed with the project secret (signature recomputed and compared).
- Existing webhook unit/integration suites pass; migration 0009 upgrade/downgrade/re-upgrade verified on SQLite; `ruff check .` clean, `mypy app` clean. Full suite on PR CI.

## Risks
Per-project secrets are stored in the DB (plaintext) — same trust boundary as the DB itself; masked in API responses. Acceptable for this deployment model, noted here explicitly.

## Follow-ups
None in this PR.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
