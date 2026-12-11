# Deployment

## Install shapes (ADR-012)

| Install | Provides |
| --- | --- |
| `pip install modeldriftwatch` | Core: drift, performance, recommendations, charts/reports without the Evidently appendix |
| `.[streaming]` | + River ADWIN/DDM stream monitors |
| `.[reports]` | + Evidently cross-check/appendix in reports |
| `.[challengers]` | + River online challenger and LightGBM challenger |
| `.[all]` | All optional extras (what the Dockerfile installs) |

Using a feature whose library is missing returns HTTP 503 with the exact
install command (e.g. `pip install "modeldriftwatch[streaming]"`), and the
report builder degrades to `"available": false` for the Evidently appendix.

## Measured footprint (2026-12-11, honest limits)

- **Docker image size: NOT MEASURED — TODO.** Docker is not installed on the
  development machine used for these phases, so `docker build .` could not be
  run. Measure with:
  `docker build -t modeldriftwatch . && docker images modeldriftwatch`
  and fill the number here. CI gain: the Docker job in Phase 7 builds the image.
- **Idle RAM (local proxy, not Docker): ~215 MB working set** for the uvicorn
  process tree (base install, SQLite, `/health` only, Python 3.13.7, Windows).
  Measured by launching uvicorn from a base-only venv, waiting for `/health`,
  and summing `WorkingSet64` over the process tree.
- **Peak RAM under load: NOT MEASURED — TODO.** Batch drift on large frames
  and Evidently reports are the peak paths; measure with the seeded demo:
  `python scripts/seed_demo.py` then upload a batch while watching RSS.

**Does it fit a 512 MB free tier?** Plausibly at idle for the core service
(~215 MB local idle proxy leaves headroom), but this is **not verified** for
the Docker image or under load — do not quote it as a measured fact until the
Docker build and a loaded run are measured. The optional libraries are imported
lazily, so idle RSS does not include river/evidently/lightgbm.

## Runtime

- Docker: `docker compose up --build` (Postgres + app, migrates, seeds demo, serves :8000).
- Render: `render.yaml` Blueprint (free web + free Postgres; see README limits).
- Local: venv + `uvicorn app.main:app` with `DRIFTWATCH_DATABASE_URL` set
  (SQLite works for local/demo use; see Phase 6 for the SQLite fallback mode).
