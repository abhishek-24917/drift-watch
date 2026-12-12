## Summary
Fixes issue #10: on Elec2, measured degradation never escalated past INVESTIGATE. The RETRAIN threshold was innocent — two masking bugs were.

## What changed
- **Delayed-label fallback** (`recommend/engine.py`): when the evaluated batch has no labels yet, performance is measured on the most recent *labeled* batch, with an explicit evidence note. Previously `_performance_for_run` returned "unavailable" immediately for the unlabeled newest batch.
- **Feature-scoped quality checks** (`drift/quality.py`, `drift/aggregate.py`): schema/envelope/dtype checks now apply only to feature columns (`excluded_columns` threaded from `feature_roles`). A scored batch legitimately lacks `target` (labels pending) and `row_key` legitimately leaves the reference envelope — both previously fired critical/warning findings, and R3 pre-empted R4 on every Elec2 batch.
- **Case study rerun** (2026-12-12, outputs saved in `docs/case-study/`): same drift/accuracy numbers; recommendations now RETRAIN 28, MONITOR 3, INVESTIGATE 3 of 34 (first RETRAIN at batch 7; worst-batch evidence: F1 −0.87, 95% CI [−0.886, −0.852]). Write-up/README/ROADMAP/notebook updated from the new outputs.

Closes #10.

## How I verified
- New integration test: degraded labeled batch behind an unlabeled shifted batch now evaluates to RETRAIN/R4 with the delayed-labels evidence note.
- New unit test: quality checks exclude non-feature columns directly and via `compare_dataframes` feature_roles.
- Elec2 probe before/after: R3_quality_critical every batch → R4_drift_and_degraded with bootstrap evidence at batch 24.
- `ruff check .` clean; `mypy app` clean; targeted test files exit 0. Full suite + coverage on PR CI.

## Risks
Behavior change is scoped: fallback only when the evaluated batch has zero labels; quality exclusion only where callers supply explicit feature roles (inferred-role calls unchanged).

## Follow-ups
None for #10.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
