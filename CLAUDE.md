# DriftWatch — Project Guide for Claude Code / AI Agents

> Production-style ML monitoring platform: detects covariate/data drift, prediction
> drift, concept drift, and measured performance degradation, and recommends
> `NO_ACTION | MONITOR | INVESTIGATE | COLLECT_LABELS | RETRAIN` with evidence.
>
> Full brief: `PROJECT_BRIEF.md` (root, if present). Methodology: `docs/methodology.md`
> (to be created in Phase 1+). Decisions: `docs/decisions.md`.

---

## 1. Core idea — never conflate the four signals

A model is trained on a **reference dataset**; after deployment **incoming batches/streams**
are compared against it. DriftWatch answers four *separate* questions:

1. **Did inputs change?** (covariate/data drift, per-feature + overall)
2. **Did outputs change?** (prediction drift)
3. **Did inputs→target relationship change?** (concept drift — provable only with labels;
   hinted at by streaming error-stream detectors)
4. **Did the model get worse?** (performance degradation — only measurable once
   ground-truth labels arrive, often delayed)

**Critical rule:** data drift ≠ accuracy loss, and accuracy can drop with no visible
input drift (pure concept drift). Never claim degradation without labels. The
recommendation engine reasons over all four signals together; the UI shows them
as four separate indicators.

**Model-less mode is the default (public demo):** projects may register reference
data that already contains a `prediction` column (and optionally a `target` column),
with no model file. Incoming batches likewise carry their own predictions. Loading
arbitrary pickles is RCE — see §9 Security.

## 2. Tech stack (fixed — do not substitute without an ADR)

| Area | Choice |
|---|---|
| Language | Python 3.11+ |
| ML | scikit-learn, LightGBM |
| Streaming/drift | River (ADWIN, DDM/EDDM/HDDM, online models) |
| Monitoring cross-check | Evidently AI (report sections + cross-check; **never the only implementation**) |
| Data | pandas, NumPy, SciPy |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic |
| Database | PostgreSQL (large raw data as Parquet files on a volume, not in Postgres rows) |
| Frontend | Plain HTML/CSS/vanilla JS (ES modules), no framework, no build step |
| Charts | Plotly.js (client) + Plotly Python (static report export) |
| Tooling | pytest, pytest-cov, ruff, mypy, pre-commit, Docker, docker-compose, GitHub Actions |
| Deployment | Render via `render.yaml` Blueprint |

### Version rule (non-negotiable)
Evidently and River change public APIs across versions. Before using either:
pin exact versions in `pyproject.toml`, inspect the installed package
(`pip show`, `help()`, source/docs), and code against the *installed* API.
Wrap both behind thin adapters — **the only files allowed to import them directly
in service code paths**:

- `app/adapters/evidently_adapter.py`
- `app/adapters/river_adapter.py`

Never guess method names. If an API has changed vs. this brief, say so and propose
the closest alternative (Working Agreement §3).

### Own the statistics
Core metrics (KS, PSI, chi-square, effect sizes, BH correction, bootstrap CIs)
are implemented in NumPy/SciPy under `app/services/drift|performance/`.
Evidently/River are cross-checks, streaming detectors, and report renderers.
Tests assert our PSI/KS agree with SciPy/Evidently within tolerance.

## 3. Repository layout (target)

```
driftwatch/
├─ pyproject.toml  README.md  CLAUDE.md  PROJECT_BRIEF.md
├─ docker-compose.yml  Dockerfile  render.yaml  .env.example  Makefile
├─ .github/workflows/ci.yml
├─ alembic/ …
├─ app/
│  ├─ main.py  config.py  deps.py
│  ├─ api/        # projects, models, datasets, batches, labels, drift,
│  │              # performance, stream, reports, recommendations, health
│  ├─ db/         # models.py, session.py, repositories/
│  ├─ schemas/    # Pydantic v2 request/response models
│  ├─ adapters/   # evidently_adapter.py, river_adapter.py
│  ├─ services/
│  │  ├─ drift/        # numerical.py categorical.py quality.py multivariate.py aggregate.py
│  │  ├─ streaming/    # adwin_monitor.py error_monitor.py simulator.py
│  │  ├─ performance/  # metrics.py labels.py comparison.py
│  │  ├─ incremental/  # river_challenger.py lgbm_challenger.py
│  │  ├─ recommend/    # rules.py engine.py
│  │  └─ reports/      # builder.py templates/
│  └─ static/     # index.html, css/, js/ (ES modules), assets/
├─ benchmarks/  notebooks/  scripts/  tests/ (unit/, integration/, e2e/)  docs/
```

## 4. Architecture

```
frontend (static HTML/JS/Plotly)
        │  REST + SSE (live stream view)
FastAPI app ──► services layer ──► PostgreSQL
        │            ├─ drift/ · streaming/ · performance/
        │            ├─ incremental/ · recommend/ · reports/
        └─ model registry (files on disk/volume; metadata in DB)
```

API is versioned under `/api/v1`, OpenAPI-documented. Write endpoints require
`X-API-Key` header (env-configured). Structured JSON logging with request IDs.
Consistent error format, pagination, request-size limits, CORS config.

## 5. Data model (PostgreSQL via Alembic)

Projects · model_versions (nullable artifact for model-less; `feature_schema` +
`feature_importance` JSONB) · reference_datasets (`stats_json` cached per-feature
quantile bins/category freqs/min-max/missing-rate) · batches · predictions
(`row_key`, prediction/proba, nullable label + label_received_at) ·
drift_runs (`config_snapshot` JSONB) · feature_drift_results ·
stream_events · performance_snapshots · challenger_snapshots ·
recommendations (evidence JSONB) · reports · alerts.

Indexes: `(project_id, received_at)`, `(drift_run_id, feature)`.
Raw large data → Parquet on volume, never Postgres rows.

## 6. Methodology (implement exactly; document in `docs/methodology.md`)

Full spec in `PROJECT_BRIEF.md` §METHODOLOGY. Essentials:

- **Numerical:** two-sample KS (`scipy.stats.ks_2samp`); PSI with 10 reference-quantile
  bins (open-ended ends, ε=1e-4 smoothing; `<0.1` none, `0.1–0.25` moderate, `>0.25` high);
  Wasserstein distance normalized by reference std as effect size. A feature is
  `drifted` **only if** significant (BH-adjusted p < α) **AND** practically meaningful
  (PSI ≥ min_psi **or** normalized Wasserstein ≥ min_effect). Both gates configurable
  and shown in UI. Batches < `min_batch_size` (default 200) → `low_confidence`, never "critical".
- **Categorical:** chi-square homogeneity (rare → `__other__`), PSI on proportions,
  unseen-category rate, missing-category flags.
- **Quality:** missing-rate change, schema mismatch, out-of-range share (ref min/max
  or 0.5–99.5 pctile envelope), constant columns, duplicates — separate from drift
  (a °C→°F unit change is quality/drift, not "concept drift").
- **Multivariate:** IsolationForest fit once per model version on reference numerics;
  batch anomaly rate vs. reference-calibrated threshold (1st pctile of ref scores),
  binomial test; simple per-feature attribution for top anomalous rows.
- **Prediction drift:** same tests on prediction column (regression) or predicted-class
  distribution + mean probability (classification). Detect label drift when labels exist.
- **Streaming (River):** ADWIN per numeric feature (row-by-row, configurable `delta`),
  events → `stream_events`; error-stream detectors (ADWIN + DDM/EDDM/HDDM for
  classification) once labels arrive = concept-drift signal. Async background task per
  project, bounded queues, pause/resume, SSE to frontend. Document batch-vs-ADWIN difference.
- **Performance (delayed labels):** labels joined by `row_key`; track coverage + delay.
  Regression: MAE/RMSE/MAPE/sMAPE/R². Binary: accuracy/precision/recall/F1/ROC-AUC/
  log-loss/Brier. Multiclass: accuracy/macro-F1/log-loss. Before-vs-after with
  bootstrap CIs + significance test → "degraded / no significant change / insufficient labels".
  No labels → say so explicitly; label-free proxies labelled as proxies only.
- **Challengers:** champion frozen. River prequential challenger + LightGBM sliding-window
  challenger. Beating champion by margin on enough labels = RETRAIN evidence (which
  strategy). Never auto-replace; explicit "promote" creates a new model version.

### Recommendation engine (explainable rules, unit-tested)
Ordered rules → action, severity (`OK|WATCH|WARNING|CRITICAL`), confidence 0–1
(from sample size, label coverage, signal agreement), summary sentence, structured
evidence list, and "why not" notes (e.g. *"not recommending retrain because performance
change is not significant"*). Key rows: no drift → `NO_ACTION`; minor low-importance
drift → `MONITOR`; drift + no/low labels → `COLLECT_LABELS`+`INVESTIGATE` (drift ≠
degradation); quality break → `INVESTIGATE` before retraining; degradation without
drift → `INVESTIGATE` (suspect concept drift); drift + degradation → `RETRAIN`;
challenger wins → `RETRAIN` (name it); tiny batch → `MONITOR` "insufficient evidence".

## 7. Commands (target — update as phases land them)

```bash
make up            # docker-compose up (app + Postgres + volume)
make test          # pytest (with coverage)
make seed          # scripts/seed_demo.py — seeded public demo
make benchmark     # benchmarks/ harness
make lint          # ruff check + ruff format --check
make typecheck     # mypy app/
pre-commit run --all-files
```

Local dev without Docker: `uvicorn app.main:app --reload` (needs Postgres; see
`.env.example`). Health: `GET /health`, readiness: `GET /ready`.

## 8. Testing (non-negotiable)

- Known-answer stats tests (identical → PSI≈0/KS n.s.; hand-computed PSI; shifted
  normal; SciPy/Evidently agreement within tolerance; BH vs reference impl).
- Property tests (hypothesis): non-negative metrics, NaN safety.
- False-positive test: 200 stationary sims, FP rate ≈ nominal.
- Detection test: injected sudden/gradual drift detected within bounded delay.
- Rule-engine tests: **every** decision-table row, incl. drift-without-degradation
  and degradation-without-drift.
- API integration tests vs real Postgres (TestClient); E2E smoke: create project →
  upload reference → simulate drift → assert RETRAIN/INVESTIGATE + report exists.
- Target ≥85% coverage on `app/services/`. CI: ruff + mypy + pytest-cov on every push.

Performance target: 100k rows × 50 features analyzed in a few seconds — vectorized
NumPy, cached reference stats, no per-row Python loops in batch drift paths.

## 9. Security & robustness

- **Pickle/joblib upload = arbitrary code execution.** Gate behind `ALLOW_MODEL_UPLOAD`
  (true locally, **false on public demo**), subprocess loading with resource limits
  when enabled, size/extension validation, prominent README warning. Prefer model-less
  mode; ONNX is a stretch goal.
- Cap upload sizes/rows/columns; server-generated filenames; reject path traversal;
  sanitize column names/dtypes before queries/paths; parameterized queries only.
- All randomness seeded and recorded in `config_snapshot`.
- Graceful NaN/inf, constant columns, empty/tiny batches, single-class labels.
- No dead features or fake UI data: everything displayed comes from real computation.
  Synthetic data only when clearly labelled "simulation".

## 10. Code conventions

- Python 3.11+, type hints everywhere, docstrings stating the statistical definition
  and reference for every metric (explainable in an interview).
- Pydantic v2 for all schemas; SQLAlchemy 2.0 typed mappings; Alembic for every schema change.
- Small, focused modules matching §3 layout; services free of FastAPI imports
  (routers are thin adapters over services). Only adapters import River/Evidently.
- Conventional-commit style: `feat(drift): add PSI with quantile bins`.
- Record non-obvious choices in `docs/decisions.md` (ADR style, one entry per decision).
- Be honest about limits (docs + README): no accuracy claims without labels, ADWIN
  sensitivity/FP trade-off, KS sample-size sensitivity, etc.

## 11. Working Agreement (how the agent must operate)

1. **Plan first.** Before each phase: state plan, files to touch, risks. Ask ≤3
   clarifying questions, only if blocking. Otherwise choose sensible defaults and
   record them in `docs/decisions.md`.
2. **Verify, don't assume.** Check installed versions/APIs before using them. If the
   brief conflicts with reality (API changed, free-tier limit), say so and propose
   the closest alternative.
3. **Tests with code.** Run full suite + ruff + mypy before declaring a phase done;
   show actual command output summary.
4. **Small commits**, clear messages.
5. **No dead features/fake data in UI.** Synthetic data labelled as simulation only.
6. **Keep it explainable.** Readable code, statistical docstrings.
7. **Be honest about limits.**
8. **After each phase:** what was built · how to run · what's tested · known gaps · next phase.

## 12. Phased build plan

| Phase | Scope | Done when |
|---|---|---|
| 0 Scaffolding | Repo, tooling, CI, docker-compose, config, `/health`, DB+Alembic baseline, this file | `make up` serves `/health`, CI green |
| 1 Statistical core | Numerical/categorical/quality drift, BH, effect-size gating, aggregate decision, known-answer tests, Evidently/SciPy cross-checks; `notebooks/01_stats_walkthrough` | Tests pass, notebook reproduces results |
| 2 Data model + ingestion API | Projects, reference upload (cached stats, IsolationForest, importance), batch→drift run, query endpoints | Integration tests pass |
| 3 Performance monitoring | Delayed labels, metrics, coverage, before/after bootstrap CIs | Tests pass |
| 4 Streaming | River ADWIN/error detectors, stream manager, SSE, simulator + ground-truth log | Tests pass |
| 5 Incremental learning | Champion vs River vs LightGBM challengers, promote flow | Tests pass |
| 6 Recommendation engine + alerts | Rule table, confidence, evidence | Every rule tested |
| 7 Frontend | All views (overview, wizard, drift explorer, performance, live stream, reports, benchmarks), vanilla JS/Plotly, light/dark, a11y, responsive | Built against real API, states polished |
| 8 Reports | HTML+JSON (Plotly, Evidently appendix), on-demand + scheduler | Tests pass |
| 9 Benchmarks | Detector harness (delay, FPR, feature-ID P/R), results page, `docs/methodology.md` with measured results | `make benchmark` reproducible |
| 10 Hardening + deployment | Security checklist, load check, Render Blueprint, seeded demo, README (Mermaid diagram, screenshots, demo script) | Deployed demo live |

Stop and report after each phase. Do not ask for the whole project in one shot.
Stretch goals (only after Phase 10): domain-classifier drift AUC, SHAP explanations,
webhook alerts, ONNX support, label-free performance estimation, user auth,
Prometheus `/metrics`.
