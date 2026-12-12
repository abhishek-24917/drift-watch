## Summary
PR 3 (docs consistency): de-phased methodology/comments, baseline folded into CHANGELOG, current measurements dated, README anchor + claim reconciliation.

## What changed
- **methodology.md**: status key rewritten ("implemented behavior", no Phase/planned markers); section headings §4–§8 and the recommendation engine now marked implemented; stale `app/services/...` path fixed to the packaged path.
- **baseline.md deleted**, content moved into `CHANGELOG.md` as a dated "Baseline measurements (2026-12-11)" subsection (historical numbers, labeled as such).
- **Comment noise**: `Phase N`, `ADR-x`, `#N` references stripped from Python comments/docstrings, `.env.example`, `dependabot.yml`, and `Makefile` (grep-verified clean across those paths); Makefile header Windows comment fixed; `.env.example` now points at `modeldriftwatch/app/config.py`.
- **ROADMAP/deployment**: current measured range (254–287 MB, image 1.53 GB) with explicit measurement date (2026-12-12).
- **README**:
  - New short **Install shapes** section (the `[extras]` link now resolves to `#install-shapes`).
  - Benchmarks section leads with the **per-scenario table**, pooled Wilson-CI table second, plus an explicit "benchmarks are synthetic injections" sentence.
  - Stale "Isolation Forest false-alarms (20% stationary)" limitation corrected to the n=100 figure (1% [0.2, 5.4]).
  - RETRAIN headline already reconciled with `recovery_results.json` in Phase 5 (recovery mean 0.722 vs frozen 0.733 Elec2, stated in case study; README sentence matches).
  - AI-assistance note rewritten to verifiable process facts only (agent-implemented from written instructions, PR+CI-gated merges, saved script outputs, owner-held credentials/decisions).

## How I verified
- `git grep` for Phase/ADR/issue patterns over *.py + .env.example + dependabot.yml + Makefile returns nothing.
- Full local suite exit 0, coverage 87.79%; `ruff check .` clean; bare `mypy` clean. PR CI is the matrix check.

## Risks
Docs/comments only (plus the baseline deletion, content preserved in CHANGELOG).

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
