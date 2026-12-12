# Architecture Decision Records (ADR)

One short entry per non-obvious choice. Newest last.

## ADR-001 — Canonical Python 3.12 in Docker/CI; 3.11+ supported, 3.13 local OK
- **Context:** Brief requires Python 3.11+. Local machine runs 3.13.7; Docker is absent locally.
  ML wheels (LightGBM/River/Evidently) historically lag the newest CPython.
- **Decision:** `requires-python = >=3.11,<3.14`. Docker + CI pin **3.12**. Code must not use
  3.12+-only stdlib features without a guard. Verify ML extras on 3.12 before Phase 1/4/5.
- **Consequence:** Local Phase 0 verification runs core stack on 3.13; `make up`/CI exercise 3.12 + Postgres.

## ADR-002 — ML libraries in a `[ml]` extra until their adapter phases
- **Context:** Brief: pin exact versions, inspect installed River/Evidently APIs before coding against them.
- **Decision:** Phase 0 pins `scikit-learn==1.9.1`, `lightgbm==4.7.0`, `river==0.27.0`,
  `evidently==0.7.23` in `[project.optional-dependencies].ml` (versions confirmed available on PyPI
  via `pip index`, 2026-12-09). They are **not** installed/required until Phases 1/2/4/5, when their
  adapters are written against the inspected API. Move into main dependencies in the phase that
  first imports them, after a successful install + smoke import on 3.12.
- **Consequence:** Phase 0 `pip install -e .[dev]` stays light and green; no speculative API use.

## ADR-003 — Incremental DB schema (Phase 0: `projects` only)
- **Context:** Full 13-table schema in the brief vs. reviewable migrations.
- **Decision:** Alembic baseline `0001` creates only `projects`. Remaining tables land with the
  phase that first reads/writes them (Phase 2 ingestion).
- **Consequence:** Every migration maps to working code; no dead tables.

## ADR-004 — App factory + settings injection for tests
- `create_app(settings=None)` builds engine/session factory on `app.state`; tests inject a SQLite
  `Settings`. PostgreSQL is exercised in CI (service container, incl. `alembic upgrade head`) and compose.
- Health router is mounted at root (`/health`, `/ready`); domain APIs go under `/api/v1`.

## ADR-005 — Environment (verified 2026-12-09)
- Local: Python 3.13.7, git 2.55, **Docker not installed** → `make up` verified only in CI/compose-capable
  environments; local verification uses venv + SQLite + TestClient. This is a known gap, not a silent pass.

## ADR-006 — Evidently 0.7.23 verified; plotly pinned <6; evidently+sklearn → main deps (Phase 1)
- **Verified by running it** (not guessed): `Report([DataDriftPreset()]).run(current, reference)`
  (current FIRST), `snapshot.dict()["metrics"]` → per-column `ValueDrift` KS p-values.
  Adapter: `app/adapters/evidently_adapter.py` (only importer). Evidently emits import-time
  DeprecationWarnings (np.core alias under NumPy 2.x, litestar `Dependency`) — suppressed
  narrowly inside the adapter call, since pytest runs with `error::DeprecationWarning`.
- **Plotly conflict:** evidently 0.7.23 requires `plotly<6,>=5.10.0` → main pin changed
  `plotly==6.9.0` → `plotly==5.24.1`. Client-side Plotly.js is unaffected.
- **Deps:** `evidently==0.7.23` + `scikit-learn==1.9.1` moved from `[ml]` extra to main
  dependencies (Phase 1 cross-check imports them; sklearn is also evidently's own dep and
  Phase 2's IsolationForest). `river`/`lightgbm` stay in `[ml]` until Phases 4/5 verify them.
- **Mypy:** pandas/scipy have no usable stubs in this env → `ignore_missing_imports` override
  for `pandas.*`/`scipy.*`; our code uses `NDArray[np.float64]` + casts at boundaries.

## ADR-007 — Schema inference conventions + synchronous Phase 2 analysis
- **Inference (when no explicit schema):** case-insensitive names — `prediction*`/`proba` →
  prediction, `target|label|y_true|actual` → target, `row_key|id|prediction_id` → id,
  datetime dtype → datetime, numeric → numerical, else categorical. Explicit client schema wins.
- **Batch analysis is synchronous in Phase 2** (upload returns the completed drift run).
  Background jobs + status polling are deferred; the response shape already carries the run id.
- **Uploaded model artifacts (only when `ALLOW_MODEL_UPLOAD=true`) are stored, never loaded**
  in Phase 2. Subprocess-isolated loading is Phase 10 hardening; model-less mode is the product path.
- **Feature importance:** RandomForest impurity vs reference target when usable (method recorded);
  otherwise equal weights (method recorded) — never silently fabricated.

## ADR-008 — River 0.27 detector protocol (verified by running it, Phase 4)
- `river.drift.ADWIN(delta).update(x)` returns **None** in 0.27; detection is the
  `.drift_detected` property read after each update (properties: width, estimation,
  n_detections). Older-River style `if detector.update(x):` silently never fires — probed and caught.
- Binary detectors live in `river.drift.binary` (`DDM`, `EDDM`, `HDDMA` — not `river.drift.DDM`/`HDDM_A`).
- Online models: `river.compose.Pipeline` (no `river.pipeline` module in 0.27) — relevant again in Phase 5.
- Probe evidence: ADWIN +3σ shift detected 11 rows after onset; 0 FP on 2,000 stationary rows (delta=0.002).
- `river==0.27.0` promoted from `[ml]` extra to main deps; `lightgbm` remains in `[ml]` until Phase 5.
- Simulator note: champion prediction = base formula + small noise (not 0.9×target, which biased
  baseline MAE to ~13 and masked concept-shift ratios); daily-only seasonality so the
  no-input-drift control halves are genuinely comparable.

## ADR-009 — Challengers: HAT online model + LightGBM temporal holdout (Phase 5)
- River 0.27 online trees use ``seed=`` (not ``random_state=``) and expose ``predict_one``/``learn_one``;
  no ``SGDRegressor`` (use ``LinearRegression`` if a linear challenger is ever needed — not used).
  Verified prequentially: HAT MAE 0.002 on the last 100 rows after a concept flip.
- LightGBM 4.7.0 installed and smoke-tested; promoted to main deps (the `[ml]` extra is retired —
  every optional dep has now been API-verified in its phase).
- Honest evaluation: River = test-then-train rolling window vs champion on the *same* recent rows;
  LightGBM = train first 80%, judged on the final 20% temporal holdout (in-sample flagged when window <100).
- A challenger result needs ≥100 labeled rows and a ≥5% relative margin on the primary metric to
  count as "beats champion". Promotion is explicit-only and persists the challenger artifact (joblib)
  recorded on the snapshot; it never loads user-supplied artifacts.

## ADR-010 — Deployment fallback + load hardening (Phase 10)
- **Render free tier verified (Dec 2026):** web spins down after 15 min idle (512 MB RAM, 750 h/month);
  Postgres is 1 GB and **expires 30 days after creation** (+14d grace, then deleted); filesystems are
  ephemeral (no persistent disks on free). Chosen fallback: `DRIFTWATCH_SEED_DEMO=true` re-seeds the
  demo on every boot when its reference file is missing (`scripts/seed_demo.py --if-needed`, run by the
  Docker CMD after migrations). Durable data requires a paid Postgres/disk — documented in README/render.yaml.
- **Model artifacts are never loaded** (stronger than subprocess isolation): uploads are stored only,
  gated by `ALLOW_MODEL_UPLOAD=false` by default. Promoted challenger artifacts are ModelDriftWatch-generated.
- **Load check (100k×52 Parquet, local SQLite):** reference registration 60.8s → 10.6s and batch analysis
  17.5s → 11.2s after (a) deterministic ≤20k subsamples for RandomForest importance and IsolationForest
  training (both documented in-method), and (b) vectorized bulk prediction inserts. Pure drift comparison
  alone measured 4.6s earlier; the remainder is parsing, Parquet IO, DB writes, and recommendation.
- Security headers: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.

## ADR-011 — Rename DriftWatch → ModelDriftWatch (2026-12-11)
- **Context:** "DriftWatch" collides with existing projects (PyPI package, Rust crate, other GitHub repos). The brief left `<NEW_NAME>` unfilled; the owner chose ModelDriftWatch after collision checks (2026-12-11: PyPI `modeldriftwatch` → 404/free, GitHub name search → 0 results; rejected driftlens/driftguard etc. as taken).
- **Decision:** Rename user-facing name everywhere (README title, UI strings, FastAPI title, report template, docs, pyproject `name = "modeldriftwatch"`, Render service/DB names, Compose project name). Keep the Python package directory `app`, the `DRIFTWATCH_` env prefix, DB-internal user/db names, and localStorage keys unchanged for backward compatibility — renaming those would break existing deployments for no user benefit.
- **Manual steps for the owner** (not done by the agent): rename the GitHub repo drift-watch → modeldriftwatch in Settings → General → Rename (GitHub redirects old URLs, but update `Homepage` in pyproject/README badges and any Render service links afterwards); optionally rename the Render service/database there too; update the GitHub Pages source if the old repo name is referenced elsewhere.
- **Update (2026-12-11): done with owner authorization** — repo renamed via `gh repo rename modeldriftwatch --yes`, remote auto-updated, Homepage/Repository/Issues and badge/issue links updated, Pages URL `https://abhishek-24917.github.io/modeldriftwatch/` verified HTTP 200.

## ADR-012 — Heavy ML libraries become optional extras (2026-12-11)
- **Context:** river/evidently/lightgbm were hard dependencies, though core drift/performance/recommendation never imports them at module level (only lazily in adapters/challengers).
- **Decision:** Move them to extras — `[streaming]` river, `[reports]` evidently, `[challengers]` river+lightgbm, `[all]` everything. Adapters wrap lazy imports and raise `OptionalDependencyError` with the exact install command; a global handler maps it to HTTP 503. Reports already degrade gracefully (Evidently appendix reports `available: false`). Docker installs `.[all]`.
- **Consequence:** Base install is lighter and faster; streaming/challenger/report-cross-check features require their extra. Proved by `tests/unit/test_optional_deps.py` (subprocess import-blocking) and a real base-only venv run recorded in docs/deployment.md.

## ADR-013 — Client SDK uses httpx only; CLI uses argparse (2026-12-11)
- **Context:** Pipeline integration needs a small client + CLI. Typer is available transitively via evidently, but a base install should not depend on it.
- **Decision:** `client/` package depends only on httpx (pinned in core dependencies, since the SDK must work on a base install). CLI built on stdlib argparse for zero extra dependencies; canonical entry point `modeldriftwatch` (`[project.scripts] -> modeldriftwatch.client.cli:main`).
- **Consequence:** `pip install modeldriftwatch` gives a working SDK+CLI; no framework lock-in. If the CLI grows beyond ~8 commands, revisit Typer with a new ADR.

## ADR-014 — Conditional scipy pin for Python 3.11 (2026-12-11)
- **Context:** CI 3.11 leg failed at Install: `scipy==1.18.1` requires Python ≥3.12 (PyPI `requires_python` verified; all other pinned deps verified ≥3.11-compatible, incl. cp311 wheels for the fallback).
- **Decision:** Environment-marker split — `scipy==1.18.1` on ≥3.12, `scipy==1.17.1` (newest 3.11-compatible, verified via PyPI metadata) below 3.12. Keeps the documented `>=3.11` support (ADR-001) instead of dropping 3.11 from the matrix.
- **Consequence:** 3.11 runs one scipy minor behind; revisit when a 3.11-compatible newer scipy exists or 3.11 support is dropped.
