# Architecture

```
frontend (static HTML/JS/Plotly, app/static)
        │  REST + SSE (live stream view)
FastAPI app ──► services layer ──► PostgreSQL
        │            ├─ drift/        (ks, psi, chi2, quality, multivariate, aggregate)
        │            ├─ streaming/    (ADWIN per feature, error-stream detectors, simulator)
        │            ├─ performance/  (metrics, delayed labels, before/after comparison)
        │            ├─ incremental/  (River challenger, LightGBM window challenger)
        │            ├─ recommend/    (rule engine + evidence)
        │            └─ reports/      (Jinja2 + Plotly + Evidently appendix)
        └─ adapters/ (river_adapter.py, evidently_adapter.py — only importers of those libraries)
```

Repository layout: `app/api` (thin routers, `/api/v1`), `app/services` (business logic,
no FastAPI imports), `app/db` (SQLAlchemy 2.0 models + Alembic migrations), `app/schemas`
(Pydantic v2), `app/static` (frontend), plus `benchmarks/`, `notebooks/`, `scripts/`,
`tests/{unit,integration,e2e}`, and `docs/`. Raw uploaded data is stored as Parquet
files on a volume; Postgres holds metadata and JSON statistics only.
See the Mermaid diagram in the README for the same view.
