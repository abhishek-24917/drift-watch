# Interview prep — defend every core module

For each module: what it is in plain language, exactly where it lives, why it
was chosen over the alternatives, and five likely questions with short model
answers. Paths are relative to the repo root; line numbers drift, names don't.

## 1. Kolmogorov–Smirnov (KS) test — numeric drift

- **Plain language:** "Do these two samples come from the same distribution?"
  KS measures the largest gap between the two empirical CDFs (statistic D) and
  turns it into a p-value.
- **Where:** `app/services/drift/numerical.py` — `ks_test()` (line 53, wraps
  `scipy.stats.ks_2samp`), `numerical_stats()` (line 206).
- **Why KS over alternatives:** distribution-free (no normality assumption,
  unlike t-tests); sensitive to any distributional change, not just mean
  shifts; cheap and exact-ish at our batch sizes. Alternatives considered:
  Wasserstein distance alone (no p-value/confidence framing — we do compute
  `normalized_wasserstein()` as the effect-size companion), Mann–Whitney
  (location only, misses shape changes).
- **Q: Why not just compare means?** A mean-preserving spread change would be missed; KS sees the whole CDF.
- **Q: What breaks KS?** Huge n — everything is "significant", which is why we pair it with effect-size gating (section 5) and BH correction (section 4).
- **Q: One- or two-sided?** Two-sided: we don't hypothesize a direction a priori.
- **Q: Ties/discrete data?** KS assumes continuity; for categoricals we use chi-square, and PSI complements both.
- **Q: How do you validate it?** Cross-checked per-feature p-values against Evidently's DataDriftPreset (`app/adapters/evidently_adapter.py`, `cross_check_ks_pvalues`) and benchmarked against injected ground-truth shifts (`benchmarks/`).

## 2. PSI (Population Stability Index)

- **Plain language:** bins the reference, then sums how much each bin's share
  moved: Σ (actual% − expected%) · ln(actual%/expected%). ~0.1 = small, ~0.25 =
  large (industry heuristic).
- **Where:** `app/services/drift/numerical.py` — `psi_from_proportions()`
  (line 87), `compute_psi()` (line 102), `quantile_bin_edges()` (line 62),
  `severity_from_psi()` (line 167).
- **Why PSI over alternatives:** interpretable magnitude (not just significant/
  not), standard in credit/finance monitoring, works for both binned numeric
  and categorical shares. Vs KL divergence: PSI is symmetric and more stable
  with smoothing. We smooth bin proportions (`_smoothed_proportions`) so empty
  bins don't explode the log.
- **Q: Why quantile bins from the reference?** Equal-mass bins on the reference make the expected shares uniform and PSI comparable across features.
- **Q: Bin count sensitivity?** Real — PSI depends on it; we fix 10 bins and document it. More bins = noisier, fewer = blind spots.
- **Q: PSI thresholds are folklore?** Partly — that's why PSI is a *gate input*, never the sole drift verdict; BH-adjusted p must also pass.
- **Q: Zero-count bins?** Smoothing epsilon on proportions before the log.
- **Q: PSI for categoricals?** Same formula over category shares; unseen categories tracked separately (`unseen_category_rate`).

## 3. Chi-square test — categorical drift

- **Plain language:** compares observed category counts in the current batch
  against what the reference proportions predict; big deviations → small p.
- **Where:** `app/services/drift/categorical.py` (uses
  `scipy.stats.chi2_contingency`, line 70).
- **Why chi-square over alternatives:** the standard categorical analogue of
  KS; no ordering assumptions. Alternatives: total-variation distance (no
  p-value), G-test (similar, less standard tooling). We also surface PSI and
  unseen-category rate so the *size* of the shift is visible, not just its
  significance.
- **Q: Expected-count assumptions?** Chi-square wants adequate expected counts per cell; very rare categories make it unreliable — flagged via severity, and small batches are `low_confidence`.
- **Q: High-cardinality features?** They dilute counts; our schema inference treats non-numeric as categorical but PSI share + unseen rate carry the practical signal.
- **Q: Why not KS after encoding categories as ints?** Category codes are arbitrary — KS would "detect" meaningless order changes.
- **Q: Correction for continuity?** `correction=False` — we aggregate many features; Yates is a 2×2 concern.
- **Q: What do you do with unseen categories?** Recorded as `unseen_category_rate` and fed to quality findings; a brand-new category is often the most important drift signal.

## 4. Benjamini–Hochberg (BH) correction

- **Plain language:** testing 50 features at α=0.05 guarantees false alarms.
  BH controls the *false discovery rate* (expected share of false positives
  among rejections) instead of the stricter family-wise error rate.
- **Where:** `app/services/drift/numerical.py` — `benjamini_hochberg()` (line 142);
  applied in `numerical_stats()`/`categorical` paths and stored as
  `p_value_adjusted`.
- **Why BH over Bonferroni:** Bonferroni controls P(any false positive) and is
  brutally conservative at m=100s of features — we'd miss real drift. BH
  controls FDR, the right tradeoff for monitoring where a missed drift costs
  more than a false alarm that a human reviews.
- **Q: BH procedure in one breath?** Sort p ascending; reject all p(i) ≤ (i/m)·α up to the largest such i.
- **Q: Independence assumptions?** BH is valid under independence and common dependence structures (PRDS); features in practice are correlated, so we treat adjusted p as one gate among several, never the sole verdict.
- **Q: Why not Holm?** Holm also controls FWER — same conservatism problem as Bonferroni for monitoring.
- **Q: Where does the adjusted p show up?** `FeatureDriftResult.p_value_adjusted`, surfaced in the drift explorer.
- **Q: FDR vs FWER in one line?** FWER = P(≥1 false alarm); FDR = expected proportion of false alarms among alarms raised.

## 5. Effect-size gating (the dual gate)

- **Plain language:** significance asks "is this real?", effect size asks "is
  it big enough to care?". A feature is drifted only if BH-adjusted p passes
  **and** (PSI ≥ `min_psi` **or** normalized effect ≥ `min_effect`=0.2).
- **Where:** `DriftConfig` (`numerical.py` line 32), `_is_drifted()` in
  `app/services/drift/aggregate.py` (line 108); small-batch safeguard
  `min_batch_size=200` → `low_confidence` (`aggregate.py` line 125).
- **Why gating over p-value alone:** at n=100k, KS flags trivially small
  shifts; operations drowns in false alarms. Also why we invested in
  benchmarks showing 0% stationary false alarms for the batch gate.
- **Q: Why OR between PSI and Wasserstein effect?** They catch different shapes: PSI is bin-share movement, Wasserstein is magnitude of shift; either being large is actionable.
- **Q: Who chose 0.2 / PSI thresholds?** Set in `DriftConfig`, grounded in PSI folklore (0.1/0.25) and Cohen's small-effect convention; all configurable, all recorded in `config_snapshot` per run.
- **Q: What if n is tiny?** `low_confidence` flag; the recommendation engine must not escalate on low-confidence runs (rule R1).
- **Q: Effect size for categoricals?** PSI over shares + unseen-category rate serve the same role.
- **Q: Isn't a hard gate brittle?** The verdict is dual-gated but severity (none/low/moderate/high) is graded from PSI, so near-threshold movement is still visible.

## 6. Bootstrap confidence intervals (performance comparison)

- **Plain language:** resample the labeled rows with replacement 1,000 times,
  recompute the metric delta each time, and take the 2.5–97.5 percentiles —
  a CI for "how much did accuracy really change?".
- **Where:** `app/services/performance/comparison.py` —
  `_metric_delta_ci()` (line 36), `compare_windows()` (line 95),
  `PerformanceConfig(n_bootstrap=1000)` (line 21); consumed by
  `app/services/recommend/engine.py::_performance_for_run`.
- **Why bootstrap over a t-test on metric values:** metrics like F1/MAE have
  no simple sampling distribution; bootstrap is assumption-light and works for
  any metric. The verdict (`degraded`/`improved`/`no_significant_change`) is
  only issued when the CI excludes 0 in the bad direction.
- **Q: Why resample both windows?** Uncertainty exists in both baseline and current estimates; paired resampling of the delta captures both.
- **Q: 1,000 resamples enough?** For percentile CIs at our tolerances, yes; seed fixed (42) for reproducibility.
- **Q: What if labels are few?** `insufficient_labels` status — the tool says it cannot assess, never guesses.
- **Q: Bootstrap vs analytic CI for proportions (Wilson)?** Wilson is fine for accuracy alone; bootstrap generalizes to every metric we report.
- **Q: Percentile vs BCa?** Percentile is simpler and stable here; BCa refinements weren't worth the complexity at these n_resamples.

## 7. ADWIN / DDM streaming detectors

- **Plain language:** batch tests compare windows against a fixed reference.
  ADWIN maintains an adaptive window over a single stream and shrinks it when
  the recent mean provably differs — no fixed reference needed. DDM watches
  the *error* stream: when error rate exceeds a learned threshold
  (μ + 3σ style), the concept likely changed.
- **Where:** `app/adapters/river_adapter.py` — `make_adwin()` (line 19),
  `make_binary_error_detector()` (line 29); monitors in
  `app/services/streaming/adwin_monitor.py` — `FeatureADWINMonitor` (line 37),
  `ErrorStreamMonitor` (line 69), `StreamProcessor` (line 147).
- **Why ADWIN + dual batch tests:** streaming gives detection *delay in rows*
  (benchmarks: ADWIN median 23 rows); batch tests give *attribution* (which
  features, how big). Neither substitutes for the other — that's a core design claim.
- **Q: River 0.27 API gotcha?** `update()` returns None; you read `.drift_detected` after each update — the adapter encapsulates exactly that (verified by probing, ADR-008).
- **Q: ADWIN delta tradeoff?** Smaller delta = larger window, fewer false alarms, slower detection. Configurable per stream start; benchmarked at 0.002.
- **Q: Why an error-stream detector at all?** Concept drift (P(y|x) changes) can leave inputs untouched; only errors reveal it — and even then it's a *hint*, provable only with labels.
- **Q: ADWIN on multivariate data?** Per-feature ADWINS, aggregated as events; true multivariate stream tests are a roadmap item.
- **Q: False alarm budget?** 0% stationary in benchmarks at delta=0.002; Isolation Forest by contrast false-alarmed 20% — hence it is corroboration-only.

## 8. The recommendation engine

- **Plain language:** a pure, ordered rule list (R1–R11) over gathered
  evidence — drift, labels, stream events, challengers, quality findings —
  returning an action + severity + confidence + evidence + *why-not* notes.
  No ML model: the rules are auditable, which is the point.
- **Where:** pure rules in `app/services/recommend/rules.py` — `evaluate()`
  (line 140), `_confidence()` (line 53), `_why_not_retrain()` (line 123);
  evidence gathering + persistence in
  `app/services/recommend/engine.py` — `build_inputs()`,
  `evaluate_and_persist()`.
- **Why rules over a learned meta-model:** there is no labeled corpus of
  "correct actions"; rules encode the domain invariants directly (degradation
  claims need labels; low-confidence runs can't escalate; challengers need a
  ≥5% margin). Every verdict carries the rule_id that fired.
- **Q: Why confidence numbers from a rule engine?** `_confidence` is a transparent heuristic band (base per rule, adjusted by label coverage), surfaced with its evidence — not a calibrated probability, and we say so.
- **Q: Walk me through R4 vs R9.** R4 (drift + measured degradation → RETRAIN path) vs R9 (drift but no labels → COLLECT_LABELS/INVESTIGATE): labels are the difference between acting and asking for data.
- **Q: Why-not notes matter?** "Why not RETRAIN? No labeled degradation" is what stops alert fatigue and teaches the operator the tool's logic.
- **Q: How do challengers enter?** Only snapshots with `beats_champion` (≥100 labeled rows, ≥5% margin) feed R2; promotion is always explicit, never automatic.
- **Q: Known weakness?** On the Elec2 case study the engine stayed at INVESTIGATE despite accuracy 0.549 — RETRAIN's bootstrap-vs-reference threshold wasn't crossed. Tracked as issue #10.

## 9. Security choices

- **Plain language:** the dangerous operation in ML tooling is loading
  pickled models (arbitrary code execution). We simply never do it.
- **Where:** `app/config.py` — `allow_model_upload=False` by default;
  `app/deps.py::require_api_key` (X-API-Key on writes when configured);
  security headers in `app/main.py` middleware; upload caps in
  `app/services/ingestion.py`; webhook HMAC in
  `app/services/alerts/webhook.py::sign_body`.
- **Why store-but-never-load over sandboxed loading:** even sandboxed unpickling
  has a long escape history; model-less mode (data carries predictions) covers
  the monitoring use case without executing anything. ADR-010 records this.
- **Q: API key model?** Single shared `X-API-Key`, enforced only when configured — local dev stays open, any real deployment must set it. (Known upgrade path: per-client keys/scopes.)
- **Q: Upload safety?** Extension allowlist (CSV/Parquet), size/row/column caps, server-generated filenames, stored as Parquet after parsing — never executed.
- **Q: Webhook spoofing?** Optional HMAC-SHA256 signature header; receivers verify against the shared secret. Secrets are env-only, never committed.
- **Q: What's NOT protected?** The demo deployments are single-tenant; there is no user auth/RBAC. Stated, not hidden.
- **Q: Why DB-side JSON stats + Parquet files?** Metadata queries stay fast in Postgres; bulk data lives on the storage volume as Parquet — matches how the analysis actually reads data.
