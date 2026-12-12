# Case study: the Elec2 electricity stream (real data, measured)

Every number below comes from a run of [`docs/case-study/run_case_study.py`](case-study/run_case_study.py),
most recently re-run on 2026-12-12 after the issue-#10 fixes (see finding 2).
The original 2026-12-11 run is preserved in git history. Raw outputs: [`results.csv`](case-study/results.csv),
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
| Recommendation after labels | RETRAIN 28, MONITOR 3, INVESTIGATE 3 (of 34 evaluations; first RETRAIN at batch 7) |

## Findings, including the surprises

1. **Prediction drift fired before dataset drift** (batch 3 vs batch 7) and in
   batches where dataset drift did not fire. On this stream the model's output
   distribution moves earlier than the input gate's — the two signals are not
   redundant, which is exactly why they are reported separately.
2. **Measured degradation was real and large** — accuracy fell from 0.905 to a
   minimum of 0.549 — and after two fixes (below) the recommendation escalates
   to **RETRAIN in 28 of 34** post-label evaluations (first at batch 7).
   The original run never escalated, and investigating why (issue #10) found
   two masking bugs, neither of them the RETRAIN threshold itself:
   (a) evaluation always targeted the newest batch, whose labels had not yet
   arrived under the 2-batch delay, so measured performance read
   "unavailable" — the engine now falls back to the most recent *labeled*
   batch and says so in its evidence;
   (b) data-quality schema checks treated the legitimately-absent `target`
   column (and `row_key` envelope) as a critical pipeline break, so rule R3
   pre-empted R4 on every batch — quality checks now apply to feature columns
   only. The bootstrap evidence at the worst batch: F1 −0.87 (95% CI
   [−0.886, −0.852]) on 1,000 labeled rows.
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
- This run found (and we fixed) real bugs: binary labels submitted as CSV
  strings crashed the metrics layer (`pos_label=1` vs `'1'`, see
  `tests/unit/test_performance.py::test_binary_metrics_accept_string_labels`),
  plus the two masking bugs in finding 2 (issue #10).
