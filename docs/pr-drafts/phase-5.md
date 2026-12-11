## Summary
Real-data case study on the Elec2 electricity stream, plus a bug fix it exposed.

## What changed
- `docs/case-study/run_case_study.py`: reproducible script — downloads Elec2 via River, trains a frozen HistGradientBoosting baseline on 10k rows, streams 36×1k batches through the SDK/TestClient with labels delayed 2 batches.
- Raw outputs in `docs/case-study/`: `results.csv`, `results.json`, Plotly figures, notebook with embedded real outputs.
- `docs/case-study.md`: written only from those outputs, including negative findings.
- Fix (`fix(metrics)`): string-encoded binary labels from CSV crashed sklearn `pos_label` handling on first case-study evaluate; `compute_metrics` now normalizes integral labels, with regression test.

## How I verified (measured, saved in repo)
- Script run 2026-12-11: 45,312 rows; train accuracy 0.9009; dataset drift 29/36 batches (first batch 7); prediction drift 26/36 (first batch 3 — fired before dataset drift); labeled accuracy 0.905 first → 0.549 min → 0.807 last; recommendation INVESTIGATE in all 34 post-label evaluations, never RETRAIN (recorded as a conservative-rule limitation, not hidden).
- `ruff check .` clean; format clean; `mypy app` clean; `pytest --cov` → 87.93% (gate 85).
- Docker: not run (unavailable locally).

## Risks
Single model/seed/delay; River's scaled feature distribution. Both stated in docs/case-study.md.

## Follow-ups
Owner may rerun with different seeds/delays using the same script.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
