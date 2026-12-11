## Summary
Repository renamed `drift-watch` → `modeldriftwatch` (owner-authorized); update every repo URL in-tree to the new name.

## What changed
- `gh repo rename modeldriftwatch --yes` executed; local git remote auto-updated by gh.
- pyproject `[project.urls]`: Homepage now `https://abhishek-24917.github.io/modeldriftwatch/` (verified HTTP 200 live), Repository/Issues updated.
- README CI badge URLs and `docs/ROADMAP.md` issue links updated; ADR-011 and ROADMAP record the rename as done.

## How I verified
- `gh repo view` shows name `modeldriftwatch`; `git remote -v` points at the new URL.
- New Pages URL returns HTTP 200 (checked with Invoke-WebRequest).
- Reinstalled editable: package metadata reads the new Project-URLs.
- `ruff check .` clean. PR CI is the remaining check.

## Risks
Old URLs redirect (GitHub behavior), so external links keep working; in-tree links now use the canonical new URLs.

## Follow-ups
Create the v0.2.0 tag/release after this merges.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
