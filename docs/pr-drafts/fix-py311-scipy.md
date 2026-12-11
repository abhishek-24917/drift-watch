## Summary
Fix the Python 3.11 CI leg failing at the Install step: `scipy==1.18.1` requires Python ≥3.12.

## What changed
- pyproject: conditional scipy pin — `1.18.1` on Python ≥3.12, `1.17.1` (newest 3.11-compatible) below 3.12, via environment markers.
- ADR-014 documenting the check and tradeoff.

## How I verified
- Failing run 48739039334 log: `ERROR: No matching distribution found for scipy==1.18.1`, with pip noting 1.18.x `Requires-Python >=3.12`.
- Checked PyPI `requires_python` for every pinned dependency: scipy is the *only* pin excluding 3.11; scipy 1.17.1 declares `>=3.11` and ships cp311 manylinux wheels.
- Locally (Python 3.13.7): editable reinstall resolves scipy 1.18.1; `ruff check .` clean; drift unit tests pass.
- The 3.11 leg itself can only be verified by CI on this machine (no 3.11 interpreter) — this PR's CI run is the check.

## Risks
3.11 runs one scipy minor behind; no code depends on 1.18-only APIs (we use ks_2samp/chi2_contingency/Wasserstein primitives).

## Follow-ups
None if CI goes green; revisit the pin when dropping 3.11 or when scipy ships a newer 3.11-compatible release.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
