# Changelog

All notable changes are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/); versions follow SemVer.

## [Unreleased — tag-ready for v0.2.0]

### Added
- Client SDK (`client/`, httpx-only) and `modeldriftwatch` CLI (argparse):
  projects, batch/reference logging, delayed labels, recommendations, alerts.
- Webhook alerts on recommendation escalation to INVESTIGATE/RETRAIN:
  Slack-compatible JSON payload, optional HMAC signing, retries with backoff,
  cooldown/dedupe, persisted delivery events (migration 0008), UI listing.
- Elec2 real-data case study: reproducible script, raw outputs, figures,
  notebook (`docs/case-study.md`, `docs/case-study/`).
- SQLite fallback demo mode and external-free-Postgres deployment options
  (`docs/deployment.md`); guarded Playwright screenshot script
  (`scripts/screenshots.py`).
- CI: Python 3.11–3.13 matrix, base-install job, Docker build job.

### Changed
- Renamed DriftWatch → **ModelDriftWatch** (package `modeldriftwatch`;
  `app` package dir and `DRIFTWATCH_` env prefix kept for compatibility).
- river/evidently/lightgbm moved from hard dependencies to optional extras
  (`[streaming]`, `[reports]`, `[challengers]`, `[all]`); missing-extra
  features return HTTP 503 with an install hint.
- README rewritten around the four-signals framing, with measured benchmark
  and case-study tables.

### Fixed
- Binary classification metrics crashed on CSV-submitted string labels
  (`'0'`/`'1'` vs sklearn `pos_label=1`); labels are normalized in
  `compute_metrics` (found by the Elec2 case study).
- `ruff check .` failed on notebook cells; notebooks excluded (CI always
  linted `app`/`tests` only).

### Known limitations
See `docs/ROADMAP.md` (issues #8–#11).
