# Publishing to PyPI (owner steps)

The release workflow (`.github/workflows/publish.yml`) uses
[PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/) (OIDC) —
no API token is stored anywhere. It only runs manually
(Actions → Publish to PyPI → Run workflow); nothing publishes on tag push.

## One-time setup (owner, ~5 minutes)

1. Create/login at **pypi.org** (verify your email).
2. Check the name is still free: `modeldriftwatch` was unregistered when last
   checked (2026-12-12; availability can change — if taken, publishing will
   fail honestly, pick a new name then).
3. On PyPI: **Publishing** → **Add a new pending publisher** with:
   - PyPI project name: `modeldriftwatch`
   - Owner: `abhishek-24917`
   - Repository name: `modeldriftwatch`
   - Workflow name: `publish.yml`
   - Environment name: `pypi`
4. In this GitHub repo: **Settings → Environments → New environment** named
   `pypi` (no protection rules needed; optional reviewers are your choice).
5. Actions tab → **Publish to PyPI** → **Run workflow** (branch `main`).

First run creates the project on PyPI from the built `0.2.0` artifacts
(version comes from `pyproject.toml`). Subsequent releases: bump version,
update `CHANGELOG.md`, tag, and re-run the workflow.

## Local verification (already done in the prep PR)

```bash
python -m pip install build twine
python -m build            # dist/*.whl + dist/*.tar.gz
python -m twine check dist/*
```

The wheel ships the `app` and `client` packages and the `modeldriftwatch`
console script (`[project.scripts]`).
