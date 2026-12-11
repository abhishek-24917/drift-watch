# Case study: the Elec2 electricity stream (real data, measured)

Every number below comes from a run of [`docs/case-study/run_case_study.py`](case-study/run_case_study.py)
on 2026-12-11. Raw outputs: [`results.csv`](case-study/results.csv),
[`results.json`](case-study/results.json),
[`figures/accuracy_over_time.html`](case-study/figures/accuracy_over_time.html),
[`figures/drift_signals.html`](case-study/figures/drift_signals.html).
Notebook: [`case_study.ipynb`](case-study/case_study.ipynb).

## Setup

- **Dataset:** Elec2 / Electricity (NSW market), via the River distribution
  (`https://maxhalford.github.io/files/datasets/electricity.zip`); 45,312 rows,
  7 numeric features, binary target (UP/DOWN). This stream is documented in
  the literature as exhibiting concept drift over time.
- **Baseline:** `HistGradientBoostingClassifier` (sklearn, seed 42) trained on
  the first 10,000 rows and frozen. Accuracy on its own training window: **0.9009**.
- **Streaming:** the remaining 35,312 rows in 36 batches of 1,000 were scored by
  the frozen model and logged through ModelDriftWatch (client SDK →
  TestClient). Labels were submitted **two batches late** (delayed ground truth).
- **Signals recorded per batch:** dataset drift + drifted-feature share
  (batch dual-gate: KS/chi² + PSI + BH + effect-size gate), prediction drift
  (same tests on the prediction column), measured accuracy (only after labels),
  and the recommendation-engine action after each label arrival.

## What happened (measured)

| Quantity | Value |
| --- | --- |
| Batches streamed | 36 |
| Batches with dataset drift | 29 / 36 (first at batch 7, row 17,000) |
| Batches with prediction drift | 26 / 36 (first at batch 3, row 13,000) |
| First labeled accuracy | 0.905 |
| Minimum labeled accuracy | 0.549 (batch 24, row 34,000) |
| Last labeled accuracy | 0.807 |
| Recommendation after labels | INVESTIGATE in all 34 evaluations (never RETRAIN) |

## Findings, including the surprises

1. **Prediction drift fired before dataset drift** (batch 3 vs batch 7) and in
   batches where dataset drift did not fire. On this stream the model's output
   distribution moves earlier than the input gate's — the two signals are not
   redundant, which is exactly why they are reported separately.
2. **Measured degradation was real and large** — accuracy fell from 0.905 to a
   minimum of 0.549 — yet the recommendation **never escalated to RETRAIN**;
   it stayed at INVESTIGATE for all 34 post-label evaluations. The engine needs
   the bootstrap comparison against the reference window to reach its RETRAIN
   rule, and on this stream the (already drifted) reference comparison did not
   cross that rule's threshold. This is a stated limitation, not a silent pass:
   the tool detected and measured the degradation correctly, but its top-tier
   action was conservative here.
3. **Drift without (immediate) degradation also occurred:** early batches show
   drifted-feature share 0.286 with accuracy still 0.905 — input movement that
   had not hurt the frozen model. Drift ≠ degradation, in the data.
4. Accuracy recovered partially by the end (0.807 on the last labeled batch)
   while dataset drift kept firing (drifted share 0.714). A frozen model on a
   non-stationary stream does not degrade monotonically.

## Honest limitations of this study

- One model, one seed, one delay (2 batches). No claim generalizes beyond that.
- Features are River's distributed (scaled) version of the electricity data.
- The reference window is the same first 10,000 rows the model trained on, so
  the baseline comparison is optimistic about the champion.
- This run found (and we fixed) a real bug: binary labels submitted as CSV
  strings crashed the metrics layer (`pos_label=1` vs `'1'`). See
  `tests/unit/test_performance.py::test_binary_metrics_accept_string_labels`.
