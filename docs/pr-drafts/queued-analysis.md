## Summary
Opt-in queued (background) batch analysis for very large frames; synchronous default unchanged.

## What changed
- `?async=true` on batch upload: batch + predictions persist immediately with `status=pending`, identical extracted `_persist_analysis` runs in a FastAPI background task (own session), lifecycle `pending → processing → completed|failed` (+ `error_message`), then auto-evaluates the recommendation as the sync path does.
- Migration 0010: `batches.status/error_message/reference_dataset_id` (batch-mode FK so SQLite migrations work both directions — verified).
- `GET /projects/{id}/batches/{batch_id}` for polling; `BatchOut`/`BatchUploadOut` gain `status` (sync responses unchanged apart from the added field).
- README/ROADMAP updated.

## How I verified
- New integration test: async upload returns `pending` with no drift run, background job completes it (TestClient executes background tasks), single-batch GET shows `completed`, drift run exists; sync default still returns completed + drift_run_id inline; cross-project GET is 404.
- Migration 0010 upgrade/downgrade/re-upgrade verified on SQLite; Postgres exercised by CI alembic step.
- `ruff check .` clean, `mypy app` clean. Full suite + coverage on PR CI.

## Risks
BackgroundTasks are in-process (single worker — same constraint as streams, guarded by the #8 warning). A worker crash mid-job leaves a `processing` batch; no retry queue yet (documented behavior, status surface makes it visible).

## Follow-ups
None in this PR.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
