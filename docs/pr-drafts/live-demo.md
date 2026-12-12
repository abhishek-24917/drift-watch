## Summary
Live demo is deployed and verified; fill the README placeholders with the real URL + GIF and refresh screenshots from the live site.

## What changed
- Deployment (owner-executed in dashboards, agent-verified): Render Docker web service `modeldriftwatch` + Neon Postgres (`wandering-shape-36656313`, branch `br-crimson-wave-bd3ga7dy`), env-gated demo seeding fixed in #26. Verified live: `/health` 200, project `demo-electricity`, recommendation **RETRAIN/CRITICAL (R4)**, batches present.
- README: `<LIVE_URL>` → https://modeldriftwatch.onrender.com (with free-tier sleep note); `<DEMO_GIF>` → embedded `docs/demo.gif` captured via Playwright screencast from the live deployment (overview → drift explorer → performance).
- `docs/screenshots/*.jpg` regenerated from the live site (now show ModelDriftWatch branding instead of the pre-rename captures).
- ROADMAP owner TODO struck through as done.

## How I verified
- Live API checks: `/health` 200 `{"status":"ok"}`; `/api/v1/projects` → `demo-electricity`; latest recommendation RETRAIN/CRITICAL/R4; screenshot visually inspected (correct branding, four signals).
- Neon MCP: migrations applied (alembic 0008, all tables), seeded rows present.
- `ruff check .` clean. Full CI on this PR.

## Risks
Free-tier service sleeps when idle (noted in README). GIF is 640px/8fps (~4.7 MB) to keep the repo light.

## Follow-ups
None — deploy TODO closed.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
