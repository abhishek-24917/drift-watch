## Summary
Case-study expansion: Elec2 reruns across seeds/delays, a second real dataset (INSECTS abrupt, multiclass), and a multiclass metrics bugfix the INSECTS run exposed.

## What changed
- `fix(metrics)`: integral label normalization now applies to multiclass too (sklearn rejected object-dtype int labels as "unknown" targets — crashed the first INSECTS evaluation). Regression test added.
- `run_case_study.py` parameterized (`--seed/--delay/--out-dir`, defaults reproduce committed results). Reruns saved under `docs/case-study/reruns/`: seed7/delay5 and seed123/delay0 — both reproduce 29/36 dataset drift, 26/36 prediction drift, RETRAIN 28 (seed inert for this deterministic learner; delay shifts last-labeled accuracy 0.807→0.851/0.804 only).
- New `run_insects.py` + outputs under `docs/case-study/insects/`: INSECTS abrupt_balanced (Zenodo 10.5281/zenodo.18621582), frozen baseline train accuracy 0.9999, streamed accuracy collapses to 0.101 mean after changepoint 14,352 (min batch 0.076), dataset drift 30/45, prediction drift 39/45, RETRAIN 30/INVESTIGATE 13. Detection within one batch at 14,352/19,500/33,240; one early pre-changepoint RETRAIN at row 12,000 from reference-window staleness — documented, not hidden.
- `docs/case-study.md`, README summary, ROADMAP, notebook regenerated from the saved outputs only.

## How I verified
- All runs executed locally 2026-12-12; numbers above copied from `results.json` files in this PR.
- `ruff check .` clean; `mypy app` clean; performance unit tests pass (incl. new multiclass regression). Full suite + coverage on PR CI.
- INSECTS CSV obtained from the Zenodo archive in the search results (323 MB zip, extracted the one member; script re-downloads to temp cache or honors `INSECTS_CSV`).

## Risks
INSECTS changepoints are literature-reported stream positions; detection-delay statements are batch-start approximations (stated as such). Elec2 seed variation is honestly reported as inert.

## Follow-ups
None in this PR. Remaining selected items: coverage badge (needs Codecov token), PyPI publication (needs PyPI account setup).

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
