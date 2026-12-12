## Summary
Phase 5 (evidence): 30/100-seed benchmarks with Wilson CIs, INSECTS below-chance investigation, majority/recovery baselines for both case studies, CDN figures, Evidently claim softened.

## What changed
- **Benchmarks rerun** (310 runs/detector): 30 seeds/scenario, 100 stationary. Detection (applicable): batch 83.3% [77.2, 88.1], ADWIN 83.3% [77.2, 88.1], error-ADWIN 100% [88.6, 100], IsolationForest 80.6% [74.2, 85.7]; stationary FA: 0% [0, 3.7] band detectors, IF 1% [0.2, 5.4] (old 20% was 1/5 noise). `summary.json` gains Wilson CIs + per-scenario aggregates; README/methodology tables regenerated from it.
- **INSECTS below-chance**: investigated — not an encoding bug (same pipeline scores 0.73–0.79 pre-changepoint; post-CP segment mean 0.101 < chance 0.167 < majority 0.161). Systematic feature shift under temperature change.
- **Majority + recovery baselines** (`recovery_analysis.py`, outputs saved): Elec2 majority 0.576 / frozen 0.733 / recovery 0.722; INSECTS majority 0.161 / frozen 0.551 / recovery 0.484. Retraining on a recent window beats frozen on *neither* stream — documented honestly.
- **Figures**: all Plotly HTML regenerated with `include_plotlyjs="cdn"` — the 4.5 MB embedded copies are replaced by ~9 KB CDN pages (benchmarks figures were already CDN).
- **Evidently claim softened** (safe option vs extending cross-check to PSI/chi-square): README now states KS p-values are the only Evidently cross-check; methodology already scoped its claim to KS.
- Earlier on this branch: multiclass metrics normalization fix (object-dtype int labels) that INSECTS exposed, with regression test.

## How I verified
- Benchmark harness run locally (exit 0, 310 runs/detector); numbers copied from `benchmarks/results/summary.json`.
- Recovery analysis executed (exit 0); numbers from `docs/case-study/recovery_results.json`.
- Ruff/mypy clean; targeted tests pass; full suite + coverage on PR CI.

## Ambiguity calls
- Evidently: softened claim chosen over extending the adapter to PSI/chi-square (stated in PR description per instructions).
- Figure files: CDN versions kept tracked (~9 KB) instead of untracking entirely — the 4 MB embedded copies are gone either way; links from docs keep resolving.

## Risks
None behavioral outside the multiclass metrics fix (test-covered).

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
