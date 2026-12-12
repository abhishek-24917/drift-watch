## Summary
Slim `docs/ROADMAP.md` from struck-through history to only live content.

## What changed
- Removed the four struck-through fixed-limitation entries and the completed owner TODOs (rename, ME section, release) — all preserved in CHANGELOG.md, PRs #18–#22, and closed issues #8–#11.
- Kept, condensed: three still-true limitations (single-process guard with shared-store as future work; RAM peak scales with frame size, measured 254–275 MB; challenger categorical cap of 50 levels), the next-candidates list, and the one open owner TODO (live demo URL/GIF).
- Filename unchanged, so README links to `docs/ROADMAP.md` stay valid.

## How I verified
- `git grep ROADMAP -- README.md` links still resolve to the existing file.
- Docs-only change; CI on this PR is the check.

## Risks
None. History remains in git/PRs/issues.

## Follow-ups
Owner: deploy durable demo and fill `<LIVE_URL>`/`<DEMO_GIF>`.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
