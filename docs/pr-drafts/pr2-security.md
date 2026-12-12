## Summary
PR 2 (Security): IP-pinned webhook transport, ASGI body-size limit + cell cap, compose loopback/env-key, bounded request ids.

## What changed
1. **DNS-rebinding-safe webhooks** — `validate_and_pin` returns (host, first validated IP); `_PinnedIPTransport` connects to that IP with Host header + `sni_hostname` extension set to the original hostname. Dispatch re-validates/re-pins on *every* attempt. Unit test captures the pinned request and asserts IP host, original Host, and SNI.
2. **Body-size ASGI limit** — `BodySizeLimitMiddleware` inside the request-id wrapper: rejects declared Content-Length over `max_upload_mb + 5MB` immediately (413 envelope with request_id), and counts streamed bytes aborting mid-body for chunked uploads. Plus `max_cells` (default 50M) enforced in `read_upload` for CSV (post-parse) and Parquet (metadata pre-check).
3. **Compose hardening** — app port bound to `127.0.0.1:8000`; `DRIFTWATCH_API_KEY` read from `.env` interpolation (`${DRIFTWATCH_API_KEY:-}`), no committed default.
4. **X-Request-ID bounding** — values >128 chars or non-printable are replaced with a fresh uuid instead of echoed (test covers both replaced and valid custom ids).

## How I verified
- New tests: pinned-transport capture, cell-cap CSV+Parquet, 413 on oversized body (incl. headers), request-id replacement/preservation. Existing oversize-upload test updated: ASGI 413 now fires before ingestion 422 for >6MB bodies (both reject).
- Full local suite exit 0, coverage 87.79% (gate 85); `ruff check .` clean; bare `mypy` clean (66 files). PR CI is the matrix check.

## Risks
- Body limit overhead (+5MB over upload cap) is heuristic for multipart framing; JSON-only endpoints effectively inherit the upload-sized cap — intended.
- IP pinning uses the first resolved address; multi-A/AAAA hosts with mixed reputation still pass only if *every* resolved IP is public (validator unchanged).

## Follow-ups
PR 3 (docs consistency) next.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
