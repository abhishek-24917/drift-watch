## Summary
Phase 2 (correctness & performance): unblocked event loop, pure-ASGI middleware, background webhook dispatch, stale-batch startup sweep, SDK csv/parquet, simulator labeling, re-baseline, env-only worker-detection docs.

## What changed
1. **Blocking endpoints** — `upload_batch`/`upload_reference`/`submit_labels` converted to plain `def` (FastAPI threadpool) with a synchronous capped reader; `start_stream` builds scenario+processor via `run_in_threadpool` (manager start still needs the running loop, documented in code). Webhook dispatch now runs on a daemon thread with its own session (retry `time.sleep` off the request path); `DRIFTWATCH_WEBHOOK_BACKGROUND_DISPATCH=false` restores inline dispatch.
2. **Pure-ASGI middleware** — request-id/security headers implemented as a wrapper around the whole app (outside ServerErrorMiddleware), so unhandled-exception 500 envelopes carry headers too (test proves it on a bare Starlette app with an Exception handler).
3. **Startup sweep** — pending/processing batches from a crashed previous process are marked `failed` with an explanatory message at lifespan startup (guarded when tables don't exist yet). "Queued" renamed to "background" in docs/code messages.
4. **SDK** — labels CSV built with the `csv` module (comma row_keys round-trip); `log_batch(format="parquet")` for DataFrames with a clear pyarrow-missing error.
5. **Streaming labeling (safe option chosen)** — simulator explicitly labeled in README and stream UI ("not ingestion of your real event stream"); no fake real-row endpoint pretended.
6. **Re-baseline** — `POST /reference/from-batch` registers a labeled batch as the new reference (merging delayed DB labels when the scored parquet lacks target); promotion accepts `?reset_reference=true` (best-effort after promotion commits). Shared `_register_reference` helper extracted.
7. **Multi-worker detection** — documented as env-vars-only (bare `--workers` invisible; set `WEB_CONCURRENCY` to match) in README/config docs.

## How I verified
- New tests: 500-response security headers, startup stale sweep, background dispatch (polls until sent), SDK comma-labels + parquet round-trip, re-baseline from delayed-label batch + promote-with-reset.
- Targeted suites across ingestion/streaming/SDK/alerts/challengers/reports/recommendations/security all pass; full local suite coverage 87.87% (gate 85). `ruff check .` clean, `mypy app` clean. Full matrix on PR CI.

## Ambiguity calls (safe options)
- Streaming: labeling as simulator chosen over building a real-row ingestion endpoint (no invented schema contract).
- Webhook backgrounding via daemon thread + dedicated session (works from engine call sites without threading BackgroundTasks through every caller); opt-out env restores inline.
- Re-baseline on promotion is best-effort post-commit (promotion never fails because reset did).

## Risks
Sync-endpoint conversion relies on FastAPI threadpool execution; DB sessions in threadpool use the engine's pool (SQLite `check_same_thread=False` already set). Background dispatch is daemon-thread best-effort (process exit can drop an in-flight alert — the persisted recommendation/alert row remains).

## Follow-ups
Phase 3 (packaging) as its own PR.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
