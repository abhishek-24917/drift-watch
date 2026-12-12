## Summary
Phase 3 (packaging): single top-level `modeldriftwatch` package, `[server]` extra, bounds+lockfile, slim lock-based Dockerfile, verified author email.

## What changed
- **Single package**: `app` + `client` moved under `modeldriftwatch/` (imports rewritten package-wide; repo-root `app`/`client` shims remain for checkout dev only and are not shipped). Alembic migrations ship inside the package (`modeldriftwatch/alembic`, verified present in the built wheel along with static/templates). New console subcommands: `modeldriftwatch db upgrade` (programmatic Alembic against packaged migrations) and `modeldriftwatch serve` (uvicorn wrapper honoring `PORT`).
- **Version single-sourced**: `modeldriftwatch/__init__.py` holds `__version__`; pyproject uses hatch dynamic version; `modeldriftwatch.app.__version__` re-exports it.
- **Dependencies**: `==` pins replaced with lower bounds + major caps (conservative minor caps for API-verified river/evidently). Server deps (fastapi, uvicorn, sqlalchemy, psycopg, alembic, pydantic(-settings), python-multipart) moved to `[server]`; `[all]` spells out server+ML extras. `pylock.toml` generated via `pip lock ".[all]"` for exact deployments (Docker installs from it; local project path entry verified).
- **Dockerfile slimmed**: builder installs from lockfile + local source; runtime copies only venv + `scripts/` + `benchmarks/results` (no duplicate app copy; migrations via console script). `.dockerignore` added. Compose/CI peak-RAM step updated to the console scripts; CI base-install job now installs `.[server]`.
- **Author email verified/fixed**: GitHub account email is `abhishekjha2491@gmail.com` (via `gh api user`); pyproject corrected from the wrong-domain address.

## How I verified
- Local: editable reinstall with new extras; `import modeldriftwatch` + full app import OK; wheel build inspected (app, client, alembic env+11 migrations, static index, report template present; no top-level shim packages shipped); `twine check` not re-run (artifacts unchanged in substance, previous build passed).
- Full suite local: exit 0, coverage 87.83% (gate 85). `ruff check .` clean; `mypy modeldriftwatch/app` clean.
- Docker image size + peak RAM: re-measured by this PR's CI docker job (size step + peak-RAM step); recorded values in a follow-up docs commit on this branch before merge.

## Ambiguity calls (safe options)
- Root `app/`/`client/` shims kept for checkout compatibility but excluded from the wheel (`packages = ["modeldriftwatch"]` only) so the installed distribution has exactly one top-level package.
- `[all]` spells dependencies out explicitly rather than referencing other extras (portable across builders).
- Lock file is `pylock.toml` (pip's native lock name/format) generated for the `all` extra set.

## Risks
Large mechanical move — mitigated by full-suite green locally and CI matrix + base-install + docker jobs here. Installed-from-PyPI users importing legacy `app.*` will fail (shims are checkout-only); documented in the package docstring.

## Follow-ups
Phase 4 (CI/ops) as its own PR.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
