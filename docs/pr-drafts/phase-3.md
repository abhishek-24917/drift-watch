## Summary
Add a pipeline-integration client SDK and CLI so scheduled jobs can log batches and delayed labels programmatically.

## What changed
- `client/` (httpx only): `create_project`, `get_project`, `log_batch(frame, reference=...)`, `upload_reference`, `submit_labels`/`submit_label`, `get_recommendation`, `list_alerts`; server error envelopes surface as `ModelDriftWatchError` with the server message.
- CLI (argparse, ADR-013): `modeldriftwatch create-project|get-project|upload-reference|log-batch|submit-labels|recommendation|alerts`, `--base-url`/`--api-key` or `MODELDRIFTWATCH_URL`/`MODELDRIFTWATCH_API_KEY` env.
- `examples/pipeline_integration.py`: scheduled-job narrative — score, log, read recommendation, submit delayed labels, re-read.
- httpx promoted to core dependencies (SDK must work on a base install).

## How I verified
- `tests/integration/test_client_sdk.py` against FastAPI TestClient: full SDK flow (200 rows matched), error surfacing (404 message), API-key flow (403 without, 201 with), CLI round-trip incl. submit-labels, CLI nonzero exit on unknown project, CSV-bytes inputs.
- `ruff check .` clean; `ruff format --check app tests client examples` clean; `mypy app` clean; `pytest --cov` → 87.92% (gate 85).
- `modeldriftwatch --help` prints the subcommands (console script installed).
- Docker: not run (unavailable locally).

## Risks
Client accepts DataFrame-shaped objects by duck-typing (`to_csv`); the file-path filename is preserved for non-CSV uploads.

## Follow-ups
None blocking; README SDK example lands in Phase 7.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
