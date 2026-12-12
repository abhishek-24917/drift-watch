# Security policy

## Supported versions

Security fixes land on `main` and in the latest PyPI release
(`modeldriftwatch`). Older releases may not receive backports.

## Reporting a vulnerability

Please report privately rather than opening a public issue:

- Preferred: GitHub **private vulnerability reporting** for this repository
  ("Report a vulnerability" under the Security tab), or
- Open a draft security advisory via the repository's Security Advisories page.

Please include: affected version/commit, endpoint or component, a minimal
reproduction, and the impact you observed. Avoid including live secrets or
third-party data in reports. Allow reasonable time for a fix before public
disclosure; coordinated disclosure is appreciated.

## Security model (summary)

- **Auth fails closed.** Mutating routes require `X-API-Key`
  (`DRIFTWATCH_API_KEY`); with no key configured they return 401 unless the
  explicit local-dev opt-out `DRIFTWATCH_AUTH_DISABLED=true` is set.
  Read endpoints (project/recommendation/alert lists) are unauthenticated —
  deploy behind your own gateway if that data is sensitive. Report downloads
  and webhook-config reads/writes require the key.
- **Model upload is off by default.** Pickle/joblib artifacts are stored but
  never loaded (loading them executes arbitrary code). Model-less mode —
  data carrying its own predictions — is the supported default.
- **Uploads** are capped during transfer and parsing (bytes, rows, columns),
  allowlisted to CSV/Parquet, and stored under server-generated filenames.
- **Webhooks** pass an SSRF guard (https-only by default; resolved IPs must
  be public; no redirects). Signing secrets are env-only
  (`DRIFTWATCH_WEBHOOK_SIGNING_SECRET`) and never stored per-project.
- **No secrets in this repository.** Keys/tokens belong in environment
  variables or your platform's secret store only.
