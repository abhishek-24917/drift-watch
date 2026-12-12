## Summary
Closes issue #9: challengers now consume categorical features (one-hot encoded) instead of dropping them.

## What changed
- `collect_labeled_dataset`: schema categoricals are included, one-hot encoded over the combined labeled window (consistent columns across batches), capped at 50 distinct values per column (documented; near-unique/free-text columns dropped rather than exploding the feature space).
- Numeric parsing of y/champion predictions when all values parse cleanly — required because object-dtype targets made LightGBM reject the fit (`pandas dtypes must be int, float or bool`).
- README/ROADMAP limitation updated.

## How I verified
- New integration test: project with a `region` categorical influencing the target — dataset contains `region_north`/`region_south` dummies, and `/challengers/run` returns 201 with labeled rows.
- Existing challenger unit/integration suites pass (numeric-only behavior unchanged); `ruff check .` clean; `mypy app` clean.
- Full suite + coverage on PR CI.

## Risks
High-cardinality columns are dropped by design (cap documented in code + README). One-hot over the full collected window means a category appearing only in later batches gets a column retroactively — consistent within a run, which is what evaluation needs.

## Follow-ups
None for #9.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
