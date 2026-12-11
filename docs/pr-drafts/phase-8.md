## Summary
Phase 8: make the project defensible — interview preparation and a phase-by-phase explanation in the owner's own learning voice.

## What changed
- `docs/interview-prep.md`: for KS, PSI, chi-square, Benjamini–Hochberg, effect-size gating, bootstrap CIs, ADWIN/DDM, the recommendation engine, and security choices — plain-language explanation, exact file/function locations (verified by grep), why chosen over alternatives, and 5 likely interview questions with short model answers each. Includes honest weaknesses (e.g. Elec2 INVESTIGATE ceiling, single shared API key).
- `docs/CHANGES_EXPLAINED.md`: per-phase (0–8) 5–10 line explanations of what changed and why.

## How I verified
- Function locations cross-checked with grep against the current tree (`ks_test`, `benjamini_hochberg`, `compare_windows`, `evaluate` R1–R11, `make_adwin`, `require_api_key`, …).
- `ruff check .` clean. No code changes in this phase; full suite was green at Phase 7 (87.93% coverage) and spot-checked here (performance + webhook unit tests).

## Risks
Docs only. Line numbers may drift over time; function/class names are the stable anchors (noted in the doc).

## Follow-ups
Owner: read both docs, then re-explain each section aloud without looking.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
