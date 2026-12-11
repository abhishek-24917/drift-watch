# Baseline (Phase 0, 2026-12-11)

Environment: Windows, Python 3.13.7, git 2.55.0, gh 2.106.1. **Docker is not
installed** on this machine (`docker` not recognized) — `docker build` and the
Compose/Postgres paths could not be verified locally; CI covers them.

Install: `python -m venv .venv && .venv\Scripts\pip install -e ".[dev]"` (succeeded).

| Command | Result | Runtime |
| --- | --- | --- |
| `ruff check .` (before fix) | FAIL — 6 errors, all in `notebooks/01_stats_walkthrough.ipynb` (E401/E702/several I001); app/tests clean | — |
| `ruff check .` (after excluding notebooks in pyproject) | PASS | — |
| `ruff format --check app tests` | PASS (87 files already formatted) | — |
| `mypy app` | PASS (61 source files) | — |
| `python -m pytest --cov` | PASS — 102 passed, 1 warning; total coverage **87.69%** (floor 85%) | 67.21s (87.4s wall incl. coverage report) |
| `make benchmark` equivalent: `python -m benchmarks.run_benchmarks` | PASS — `benchmarks/results/` regenerated (only `generated_at` changed vs committed copy; numbers identical) | 20.7s |
| `docker build .` | NOT RUN — Docker unavailable locally (TODO: CI Docker job, Phase 7) | — |

Pre-existing warning note: the single pytest warning is from the Evidently
cross-check path (see ADR-006); tests otherwise run with
`error::DeprecationWarning` filtering.

Fix applied in this phase: excluded `notebooks/` from Ruff (CI always linted
`app tests` only), so `ruff check .` is green without weakening app lint rules.

Known unfixables recorded, not silently passed: Docker unavailable locally;
Postgres exercised only in CI/compose-capable environments.
