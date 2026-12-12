## Summary
PR 1 of the UI/auth fix series: report downloads work on keyed deployments, the UI explains key requirements, and the public-demo model is decided + implemented.

## What changed
1. **Reports View/Download** — `api.downloadReport()` fetches with `X-API-Key` and opens the result as a blob (anchor click, inline→new tab / download→filename from Content-Disposition). Bare `<a href>` links removed from reports view. Frontend-static test asserts the blob path and no bare download href.
2. **401 guidance** — UI error messages append where to enter the key; API-key placeholder changed from "(if configured)" to "Required for writes". **Demo model decided: opt-in demo simulation** — `DRIFTWATCH_DEMO_SIMULATION=true` (set on Render) allows unauthenticated rate-limited (per-IP/hour, 429 past quota) `stream/start`/`simulate` + stream controls only, via `require_write_or_demo_simulation`; all other writes remain key-gated, valid keys bypass the limiter. Documented in README.
3. **README auth text** corrected to fail-closed semantics (was "when the server sets…").

## How I verified
- New backend test: demo mode allows 2 anonymous simulates, 429s the third, valid key bypasses, non-simulator write still 401.
- Frontend static test: blob download present, no bare href, placeholder text.
- Full local suite exit 0, coverage 87.92% (gate 85); `ruff check .` clean; bare `mypy` clean (66 files). PR CI is the matrix check.

## Ambiguity calls (safe options)
- Demo model = opt-in simulation (not read-only-everything): preserves the demo's centerpiece interactivity without opening data writes; rate limiter is in-process per-IP (single-worker demo constraint already documented).

## Risks
Blob `window.open` via programmatic anchor click avoids popup blockers in practice (same-gesture async fetch may still be blocked in strict browsers — Download button is the reliable path).

## Follow-ups
PR 2 (security: SSRF IP pinning, body-size ASGI limit, compose hardening) next.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
