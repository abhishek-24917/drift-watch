# ModelDriftWatch

[![CI](https://github.com/abhishek-24917/modeldriftwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/abhishek-24917/modeldriftwatch/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/abhishek-24917/modeldriftwatch/graph/badge.svg)](https://app.codecov.io/gh/abhishek-24917/modeldriftwatch)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/modeldriftwatch)](https://pypi.org/project/modeldriftwatch/)

ML monitoring that keeps four signals separate — **data drift**, **prediction
drift**, **concept-drift signals**, and **measured performance degradation** —
and turns them into an explainable recommendation
(`NO_ACTION` / `MONITOR` / `INVESTIGATE` / `COLLECT_LABELS` / `RETRAIN`).

## Why this exists

**Drift ≠ degradation.** Inputs can shift while accuracy holds; accuracy can
collapse while inputs look stable (the input→target relationship changed).
Tools that show one "drift score" cannot tell those apart. ModelDriftWatch
therefore reports four signals — (1) data drift vs a reference window,
(2) prediction drift, run separately on the model's outputs, (3) concept
signals from error-stream detectors (ADWIN/DDM), and (4) measured performance
from delayed labels, with bootstrap CIs — and it **never claims degradation
without labels**. Statistics are implemented in NumPy/SciPy (KS, PSI,
chi-square, Benjamini–Hochberg correction, effect-size gating, bootstrap CIs)
and KS p-values cross-checked against Evidently's DataDriftPreset (PSI and
chi-square are this project's own implementations — see `docs/methodology.md`); River provides streaming detectors and
online challengers.

## Screenshots

![Project overview — recommendation with four separate signals](docs/screenshots/overview.jpg)

![Drift explorer — feature table, distribution overlay, ECDF, PSI heatmap](docs/screenshots/drift-explorer.jpg)

## Live demo

- Live URL: https://modeldriftwatch.onrender.com *(seeded demo; free tier sleeps when idle — first load may take ~1 minute to wake)*
- Demo GIF: ![Live demo walkthrough](docs/demo.gif) *(captured from the live deployment above: seeded project overview → drift explorer → performance)*

Try it seeded and locally in 3 minutes:

1. `make up`, open http://localhost:8000, open the seeded `demo-electricity` project.
2. Drift explorer: the shifted batch's drifted features (PSI, BH-adjusted p, severity).
3. Performance: submit delayed labels — degradation is *measured*, and only then does the recommendation say `RETRAIN`.
4. Live stream: run `concept_no_input_drift` (inputs stable, error-ADWIN fires), then `covariate_no_perf_loss` (temperature ADWIN fires, error stream silent).

## Quickstart (3 minutes)

```bash
cp .env.example .env
make up            # Docker: Postgres + app (migrations, demo seed, serve on :8000)
open http://localhost:8000
```

Without Docker (Python 3.11+; Docker is the canonical path):

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,all]"
python -m alembic upgrade head        # needs DRIFTWATCH_DATABASE_URL (see .env.example)
python scripts/seed_demo.py           # optional seeded demo
uvicorn modeldriftwatch.app.main:app --reload
```

Base install (core monitoring only, no river/evidently/lightgbm):
`pip install modeldriftwatch` — see [extras](#sdk-and-cli).

## SDK and CLI

```python
from modeldriftwatch.client import ModelDriftWatchClient

client = ModelDriftWatchClient("http://localhost:8000", api_key="...")  # if server sets DRIFTWATCH_API_KEY
project = client.create_project("churn", task_type="binary")
client.log_batch(project["id"], reference_df, reference=True)
result = client.log_batch(project["id"], scored_df)          # drift + prediction drift
client.submit_labels(project["id"], result["batch_id"], labels_df)  # delayed ground truth
print(client.get_recommendation(project["id"]))
```

```bash
modeldriftwatch create-project churn --task-type binary
modeldriftwatch upload-reference --project 1 --file reference.csv
modeldriftwatch log-batch --project 1 --file batch.csv
modeldriftwatch submit-labels --project 1 --batch-id 7 --file labels.csv
modeldriftwatch recommendation --project 1
```

Auth: write endpoints require the `X-API-Key` header when the server sets
`DRIFTWATCH_API_KEY`. The SDK sends it via `api_key=`; the CLI via `--api-key`
or `MODELDRIFTWATCH_API_KEY`. Full example: `examples/pipeline_integration.py`.

## Architecture

```mermaid
flowchart LR
    UI[Frontend<br/>vanilla JS + Plotly] -- REST + SSE --> API[FastAPI /api/v1]
    CLI[Client SDK + CLI<br/>httpx] --> API
    API --> SVC[Services layer<br/>drift · streaming · performance<br/>challengers · recommend · reports · alerts]
    SVC --> DB[(PostgreSQL / SQLite demo<br/>metadata + JSON stats)]
    SVC --> VOL[Parquet storage<br/>uploads / artifacts / reports]
    SVC -. optional .-> ADAPT[Adapters<br/>river · evidently]
    SVC -. webhook .-> HOOK[External webhook<br/>Slack-compatible JSON]
```

## Features and honest limitations

Features: dual-gate drift (p-value **and** effect size) with BH correction;
per-feature + dataset-level verdicts; prediction-drift as a separate run;
delayed labels with coverage/delay tracking and bootstrap before/after
comparison; ADWIN/DDM stream monitors + SSE live stream (simulator scenarios, not real-row ingestion); River + LightGBM
challengers (explicit promotion only, never automatic); explainable
recommendation rules with *why-not* notes; HTML/JSON reports; webhook alerts
on escalation to INVESTIGATE/RETRAIN (HMAC-signed, SSRF-guarded, retried,
deduped; per-project URLs via `PUT /projects/{id}/webhook-config`, signing
secret env-only, global env webhook as fallback);
optional [streaming]/[reports]/[challengers] extras so the core install is light;
opt-in background batch analysis (`?async=true`, poll batch status) for very large frames.

Limitations (also tracked in `docs/ROADMAP.md`):

- No performance claims without labels — by design, forever.
- Stream manager and report scheduler are **single-process** (in-memory): multi-worker deploys are detected at startup (warning) and stream starts are refused unless `DRIFTWATCH_REQUIRE_SINGLE_WORKER=false` (#8 guard; a shared-store design remains future work). Detection reads env vars only (`WEB_CONCURRENCY`/`UVICORN_WORKERS`/`GUNICORN_WORKERS`) — a bare `--workers` flag it cannot see, so set the env var to match your worker count.
- Challengers one-hot encode categoricals (columns with >50 distinct values are dropped by design).
- Value-based detectors cannot see missing-value-only breaks (quality checks do); Isolation Forest false-alarms (20% stationary in benchmarks — corroborating signal only).
- ADWIN trades sensitivity vs false alarms (`delta`); batch KS needs the effect-size gate at large n; PSI depends on bin count.
- On the Elec2 case study, two bugs initially masked measured degradation (delayed-label evaluation target; quality schema checks on non-feature columns). Both are fixed and regression-tested; see `docs/case-study.md` finding 2.

## Benchmarks (measured, saved in `benchmarks/results/`)

30 seeds per scenario (100 for stationary, for false-alarm estimation),
2,000 rows, scored against ground-truth injections (`make benchmark`;
full per-scenario table and definitions in `docs/methodology.md`):

| Detector | Detection rate (applicable, 95% Wilson CI) | Mean delay (rows, applicable) | False alarms (stationary, 95% CI) |
| --- | --- | --- | --- |
| Batch KS+PSI dual-gate | 83.3% [77.2, 88.1] | 149 | 0% [0, 3.7] |
| ADWIN (temperature) | 83.3% [77.2, 88.1] | 98 | 0% [0, 3.7] |
| Error-stream ADWIN | 100% [88.6, 100] | 23 | 0% [0, 3.7] |
| Isolation Forest (multivariate) | 80.6% [74.2, 85.7] | 177 | 1% [0.2, 5.4] |

All value-based detectors miss missing-value spikes — quality checks catch those.

## Case study (real data)

[Elec2 electricity stream](docs/case-study.md): a frozen baseline streamed
36 batches with 2-batch-delayed labels. Dataset drift fired in 29/36 batches,
prediction drift in 26/36 (earlier than dataset drift), measured accuracy fell
0.905 → 0.549 (min) → 0.807 — and the recommendation escalates to RETRAIN
(28 of 34 post-label evaluations, after two masking bugs found by this study were fixed).
Reruns at delays 0/5 reproduce the outcome; a second real dataset
(INSECTS abrupt, multiclass) shows accuracy collapsing to 0.101 mean after its
first known changepoint with detection within one batch — plus one early
false-ish alarm from reference staleness, documented honestly. Majority-class
and retrain-on-window baselines for both streams are in the case study
(retraining on a recent window does not beat the frozen model on either).
Reproducible via `python docs/case-study/run_case_study.py` and
`run_insects.py`; raw outputs and figures in `docs/case-study/`.

## Security notes

- **Model upload is off by default** (`DRIFTWATCH_ALLOW_MODEL_UPLOAD=false`):
  loading joblib/pickle artifacts executes arbitrary code, so artifacts are
  stored under server-generated names and **never loaded**. Model-less mode
  (data carries its own predictions) is the supported default.
- **Auth fails closed**: if `DRIFTWATCH_API_KEY` is unset, all mutating
  routes return 401 unless you explicitly set `DRIFTWATCH_AUTH_DISABLED=true`
  (local development only). The key is compared with `secrets.compare_digest`.
- Uploads are size/row/column capped **during transfer and parsing**
  (chunked reads abort at the byte cap; CSV row cap and Parquet
  row/column caps are enforced from headers/metadata before full parse),
  extension-allowlisted (CSV/Parquet), stored under server-generated
  filenames; responses carry `nosniff`, no-frame, and referrer security headers.
- **Webhook secrets are env-only** (`DRIFTWATCH_WEBHOOK_SIGNING_SECRET`, never
  stored per-project or returned by the API; `GET webhook-config` requires
  the API key and returns only the URL host). Webhook URLs pass an SSRF
  guard: https-only by default, DNS-resolved IPs must be public (loopback,
  private, link-local/cloud-metadata, reserved ranges rejected), and
  redirects are never followed.
- Report downloads require the API key. Compose binds Postgres to
  `127.0.0.1` only. No secrets belong in this repo.

## Deployment

Docker (`make up`), Render Blueprint (`render.yaml`), or local uvicorn —
details, footprint measurements (and honest TODOs where Docker was
unavailable), SQLite fallback mode, and external-free-Postgres options in
[`docs/deployment.md`](docs/deployment.md).

## Project structure

```
app/            FastAPI app: api routers, services (drift/streaming/performance/
                challengers/recommend/reports/alerts), db models, static SPA
client/         httpx SDK + argparse CLI (modeldriftwatch command)
examples/       pipeline_integration.py (scheduled-job example)
benchmarks/     detector harness + saved results (benchmarks/results/)
docs/           methodology, ADRs (decisions.md), architecture, deployment,
                case-study.md + case-study/, baseline.md, ROADMAP.md
scripts/        seed_demo.py, screenshots.py (Playwright, optional)
tests/          unit / integration / e2e (SQLite-backed)
alembic/        migrations
```

## Development

```bash
make test        # pytest with coverage (floor: 85%)
make lint        # ruff check + format check
make typecheck   # mypy (strict) on app/
make benchmark   # detector harness -> benchmarks/results/
make seed        # seeded demo data
make up          # docker compose up --build
```

Conventional Commits, one logical change per commit; see `docs/CHANGES_EXPLAINED.md`
for a phase-by-phase account of the v0.2.0 work.

## Roadmap

See [`docs/ROADMAP.md`](docs/ROADMAP.md) and the GitHub issues linked there.

## Contributing

Issues and PRs welcome. Please run `make lint typecheck test` before opening
a PR, keep commits atomic with Conventional Commits, and don't weaken tests
or the coverage floor to make something pass.

## License

MIT — see `LICENSE`. Author: **Abhishek Jha** ([github.com/abhishek-24917](https://github.com/abhishek-24917)).
