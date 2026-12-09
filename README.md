# DriftWatch

Production-style ML monitoring: detects **data drift**, **prediction drift**,
**concept-drift signals**, and **measured performance degradation**, then recommends
an explainable action — `NO_ACTION`, `MONITOR`, `INVESTIGATE`, `COLLECT_LABELS`, or
`RETRAIN` — with evidence.

**Core principle:** data drift ≠ accuracy loss, and accuracy can drop with no visible
input drift. DriftWatch shows four separate signals and never claims degradation
without labels. See `CLAUDE.md` (agent/project guide) and `docs/methodology.md` (Phase 1+).

## Status

Phase 0 (scaffolding) complete: FastAPI app factory, config, `/health` + `/ready`,
Postgres via SQLAlchemy 2.0 + Alembic baseline (`projects`), Docker/compose, CI
(ruff + mypy + pytest vs Postgres service), tests. Statistical core arrives in Phase 1.

## ⚠️ Security: model-upload is off by default

Loading `joblib`/`pickle` models **executes arbitrary code**. `DRIFTWATCH_ALLOW_MODEL_UPLOAD`
defaults to `false` (and must stay `false` on any public deployment). The supported
default is **model-less mode**: register reference data that already contains a
`prediction` column (optionally `target`); batches carry their own predictions.

## Quickstart

### Docker (canonical)

```bash
cp .env.example .env
make up            # app on :8000, Postgres on :5432; runs alembic upgrade head first
curl localhost:8000/health
curl localhost:8000/ready
```

### Local (Python 3.11+, venv; SQLite used by tests only)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest                    # tests (SQLite)
python -m ruff check app tests && python -m mypy app
uvicorn app.main:app --reload       # needs DRIFTWATCH_DATABASE_URL -> Postgres (see compose)
```

PowerShell equivalents for Makefile targets: run the underlying `python -m ...` commands directly.

OpenAPI docs at `/docs` once running.

## Layout

See `CLAUDE.md` §3 (repository layout) and §12 (phased plan). In short: `app/api`
(thin routers) → `app/services` (drift/streaming/performance/incremental/recommend/reports,
no FastAPI imports) → `app/db`; `app/adapters` is the only place River/Evidently may be imported.

## Limitations (honest)

- Phase 0 is scaffolding only — no drift computation yet.
- No accuracy/performance claims are possible without ground-truth labels; the
  system will say "insufficient labels" instead of guessing.
- Public-demo deployment (Render free tier: cold starts, DB/disk limits) is decided in Phase 10.
