# ModelDriftWatch

Production-style ML monitoring that detects **data drift**, **prediction drift**,
**concept-drift signals**, and **measured performance degradation** — then recommends
an explainable action (`NO_ACTION`, `MONITOR`, `INVESTIGATE`, `COLLECT_LABELS`,
`RETRAIN`) with severity, confidence, evidence, and *why-not* notes.

**Core principle:** data drift ≠ accuracy loss, and accuracy can drop with no visible
input drift. ModelDriftWatch shows four separate signals and never claims degradation
without labels. Statistics are implemented in NumPy/SciPy (KS, PSI, chi-square,
BH correction, effect-size gating, bootstrap CIs) and cross-checked against
SciPy/Evidently; River provides streaming (ADWIN/DDM) and online challengers.

```mermaid
flowchart LR
    UI[Frontend<br/>vanilla JS + Plotly] -- REST + SSE --> API[FastAPI /api/v1]
    API --> SVC[Services layer<br/>drift · streaming · performance<br/>challengers · recommend · reports]
    SVC --> DB[(PostgreSQL<br/>metadata + JSON stats)]
    SVC --> VOL[Parquet volume<br/>uploads / artifacts / reports]
    SVC --> ADAPT[Adapters<br/>river · evidently]
    ADAPT --> RIVER[River ADWIN/DDM<br/>online trees]
    ADAPT --> EV[Evidently<br/>cross-check + appendix]
```

## Quickstart

```bash
cp .env.example .env
make up            # Docker: Postgres + app (migrations, demo seed, serve on :8000)
open http://localhost:8000
```

Local without Docker (Python 3.11+; Docker is the canonical path):

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m alembic upgrade head                      # needs DRIFTWATCH_DATABASE_URL (see .env.example)
python scripts/seed_demo.py                         # optional seeded demo
uvicorn app.main:app --reload
python -m pytest                                    # full suite (SQLite in tests; Postgres in CI)
```

![Project overview — RETRAIN recommendation with four separate signals](docs/screenshots/overview.jpg)

![Drift explorer — feature table, distribution overlay, ECDF, PSI heatmap](docs/screenshots/drift-explorer.jpg)

## Live demo

- Live URL: `<LIVE_URL>` *(placeholder — fill in after deploying; see `docs/deployment.md` for the durable-demo options that avoid the 30-day free-Postgres expiry)*
- Demo GIF: `<DEMO_GIF>` *(placeholder — capture with `python scripts/screenshots.py` once Playwright is installed; do not fabricate)*

## Try the demo in 3 minutes

1. Open the app → **New project** (or find the seeded `demo-electricity` project).
2. **Setup wizard**: upload a reference CSV/Parquet that includes `prediction` (and
   ideally `target`) columns — model-less mode, no model file needed.
3. Upload a **second batch** with shifted temperatures → **Drift explorer** shows the
   drifted feature (PSI, BH-adjusted p, severity) while the overview keeps prediction
   drift separate.
4. Submit **delayed labels** (`row_key,label`) for the shifted batch → **Performance**
   shows bootstrap-CI degradation; the recommendation escalates to `RETRAIN` *because
   labels proved it* — before labels it correctly says `COLLECT_LABELS`.
5. **Live stream**: run the `concept_no_input_drift` simulation — inputs look stable,
   yet error-stream ADWIN fires. Then `covariate_no_perf_loss` — temperature ADWIN
   fires, error stream stays silent. Drift ≠ degradation, in both directions.
6. **Reports**: generate the HTML report (print to PDF) with the Evidently appendix.

## ⚠️ Security: model upload is off by default

Loading `joblib`/`pickle` artifacts **executes arbitrary code**. Therefore
`DRIFTWATCH_ALLOW_MODEL_UPLOAD` defaults to `false` (and must stay `false` on any
public deployment): artifacts are stored under server-generated names and **never
loaded or executed** by ModelDriftWatch. The supported default is model-less mode
(data carries its own predictions). Write endpoints require `X-API-Key` when
`DRIFTWATCH_API_KEY` is configured; uploads are size/row/column capped, extension
allowlisted (CSV/Parquet), stored under server-generated filenames, and served with
`nosniff`/no-frame security headers.

## Deployment (Render)

`render.yaml` is a Blueprint (free web + free Postgres). Verified limits (Dec 2026):
free web spins down after 15 min idle (512 MB RAM); free Postgres is 1 GB and
**expires 30 days after creation**; free filesystems are **ephemeral** (uploads
vanish on restart). Chosen fallback: `DRIFTWATCH_SEED_DEMO=true` re-seeds the demo
on boot whenever its reference file is missing, so the public demo always returns.
For durable user data, upgrade Postgres (and/or attach a paid persistent disk).

`docker-compose.yml` runs the same boot sequence locally: migrate → seed (if
enabled) → serve.

## Benchmarks (measured, `make benchmark`)

8 scenarios × 5 seeds, scored against ground-truth injections
(`benchmarks/results/`): ADWIN detects sudden shifts in ~23 rows; error-ADWIN is the
only detector that fires on concept drift (23 rows, 5/5); batch dual-gate has 0%
false alarms; Isolation Forest false-alarms 20% of runs (corroborating signal only);
**all value-based detectors miss missing-value spikes** — quality checks catch those.
Full table in `docs/methodology.md`.

## Architecture & docs

- `docs/methodology.md` — exact statistical definitions, thresholds, measured results, limitations.
- `docs/decisions.md` — ADRs (incl. verified River/Evidently API quirks).
- `docs/architecture.md`, OpenAPI at `/docs` when running.

## Author

**Abhishek Jha** — [github.com/abhishek-24917](https://github.com/abhishek-24917)

ModelDriftWatch was designed and built as a portfolio project demonstrating statistics,
streaming ML, and production ML engineering. Licensed under the MIT License
(see `LICENSE`).

## Limitations (honest)

- No accuracy/performance claims without ground-truth labels — ever.
- ADWIN trades sensitivity vs false alarms (configurable `delta`); batch KS needs the
  effect-size gate at large n; PSI depends on bin count.
- Value-based detectors cannot see missing-value-only breaks (quality checks do).
- Challengers use numeric features; stream manager/scheduler are single-process.
- Screenshots above are real captures of the seeded demo (dark theme); every number
  shown traces to a persisted computation.
