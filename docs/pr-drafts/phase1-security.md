## Summary
Phase 1 (Security): fail-closed auth, webhook SSRF guard + env-only secrets, capped uploads, compose/render hardening, keyed report downloads.

## What changed
1. **Fail-closed auth** — empty `DRIFTWATCH_API_KEY` now rejects all mutating routes (401) unless `DRIFTWATCH_AUTH_DISABLED=true` is explicitly set; `secrets.compare_digest` for key comparison. Dev key in `.env.example`/compose; Render `generateValue` (rule says generateValue — used exactly that). Contradictory `.env.example` comment fixed. Tests opt out explicitly via conftest env; auth tests pass explicit `auth_disabled=False`.
2. **Webhook config** — GET now requires the API key and returns host + `has_secret` only (full URL and `signing_secret_preview` removed). Per-project secrets dropped (env-only; migration 0011 drops the column) — chosen over encrypt-at-rest as the safe option. PUT rejects `signing_secret` (extra=forbid) and validates SSRF.
3. **SSRF guard** — https-only by default (`DRIFTWATCH_WEBHOOK_ALLOW_HTTP` opt-in), URL credentials rejected, every resolved IP must be globally routable (loopback/private/link-local incl. 169.254.169.254/reserved/multicast rejected; DNS failure fails closed), redirects never followed. Residual DNS-rebinding TOCTOU noted below.
4. **Upload limits during transfer/parse** — chunked capped reads (declared size short-circuit, byte cap abort mid-stream) on all four upload endpoints; CSV `nrows` cap and Parquet metadata row/column caps before frame materialization.
5. **Compose Postgres** bound to `127.0.0.1`; **report downloads** require the API key.

## Ambiguity calls (safe options)
- Per-project secrets: dropped (env-only) rather than encrypt-at-rest.
- SSRF validation runs at PUT time and again at dispatch; DNS-rebinding between check and connect remains a known residual (connecting to the resolved IP would need TLS SNI plumbing — out of scope here).
- Auth opt-out is a single explicit env bool; no per-route exemptions.

## How I verified
- New/updated tests: fail-closed 401 + explicit opt-out, SDK 401 flow, SSRF matrix (http/creds/loopback/private/link-local/metadata/localhost/DNS-failure + opt-ins), dispatch blocked-by-SSRF persists failed with 0 attempts, per-project override with global secret + signature recomputation, webhook-config GET 401/host-only, upload cap abort + parse-time row/column limits.
- Migration 0011 upgrade/downgrade/re-upgrade on SQLite clean.
- Targeted suites exit 0; full suite local: coverage 87.95% (gate 85). `ruff check .` clean, `mypy app` clean. Full matrix on PR CI.

## Risks
Existing deployments with no key configured will now reject writes until they set `DRIFTWATCH_API_KEY` (Render Blueprint generates one; compose/.env ship a dev key). This is the intended fail-closed break.

## Follow-ups
Phase 2 (correctness/perf) as its own PR.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
