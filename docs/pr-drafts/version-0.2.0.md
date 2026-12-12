## Summary
Align package version with the v0.2.0 release: `pyproject.toml` and `app/__init__.py` said 0.1.0 while the tag/release say v0.2.0.

## What changed
- `version = "0.2.0"` in pyproject; `__version__ = "0.2.0"` in `app/__init__.py`. Nothing else.

## How I verified
- Editable reinstall: importlib.metadata reports `modeldriftwatch 0.2.0` and `app.__version__ == "0.2.0"`.
- `ruff check .` clean; health tests exit 0. Full suite on PR CI.

## Risks
None — metadata only. After merge, the `v0.2.0` tag will be moved to the merge commit so the release, package, and API version agree (force-push of the tag only, disclosed here and in the commit history).

## Follow-ups
Move tag `v0.2.0` to the post-merge main commit.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
