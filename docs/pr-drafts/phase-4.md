## Summary
Webhook alerts fire when a project's recommendation escalates to INVESTIGATE/RETRAIN, with delivery events persisted in the DB and shown in the UI.

## What changed
- `app/services/alerts/webhook.py`: escalation detection (rank increase into INVESTIGATE/RETRAIN), generic JSON payload with Slack-compatible `text`, optional HMAC-SHA256 `X-ModelDriftWatch-Signature`, retries with exponential backoff, cooldown/dedupe via `project:action:severity` key. Delivery failures persist `status="failed"` with `last_error`/`attempts` and never fail the recommendation write.
- Migration `0008` extends `alerts` (channel/status/dedupe_key/attempts/last_error/payload); `AlertOut` schema exposes them; existing internal alerts keep defaults.
- Engine hook in `evaluate_and_persist` (settings injected from batch upload and the evaluate endpoint); config via `DRIFTWATCH_WEBHOOK_*` env vars documented in `.env.example` (no real secrets).
- UI: project overview now renders the alerts list (channel, status, attempts, last error).

## How I verified
- Unit tests (`tests/unit/test_webhooks.py`): escalation matrix, signed payload shape, sent+signed delivery (mocked sender), cooldown suppression (sender called once), retry-then-failed persistence (3 attempts), no-op without escalation/URL.
- Integration (`tests/integration/test_alerts_webhook.py`): shifted batch + delayed degrading labels → evaluate escalates → webhook sent once, event visible via `GET /alerts`, signature header present. (First attempt used labels matching predictions and correctly got MONITOR — drift ≠ degradation.)
- `alembic upgrade head` on SQLite applies 0008; downgrade to 0007 and re-upgrade also verified.
- `ruff check .` clean, format clean, `mypy app` clean, `pytest --cov` → 88.03% (gate 85).
- Docker: not run (unavailable locally).

## Risks
Webhook delivery is synchronous in the recommendation path (bounded by timeout × retries); set timeout/retries conservatively on slow endpoints.

## Follow-ups
None blocking. Per-project webhook URLs (vs one global) could be a later enhancement.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
