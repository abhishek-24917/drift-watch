## Summary
Keep the free-tier live demo warm with a scheduled health ping.

## Why
Cold-start check 2026-12-12: first `/health` hit timed out at 120s (retry 200 OK) — Render free services sleep after ~15 min idle, so a recruiter's first click can hang for minutes. Pinging every 10 min keeps it awake within the 750 instance-hours/month free allowance.

## What changed
- New `keep-alive.yml`: cron `*/10 * * * *` (+ manual dispatch), curls `/health` with retries, always exits 0 (best-effort; documented in-file that GitHub cron can delay and an uptime monitor is the stricter alternative).

## How I verified
- YAML parses; PR CI unaffected (scheduled workflows run from default branch after merge — this PR's runs don't exercise the schedule, stated honestly).

## Risks
GitHub cron delays may occasionally let it sleep anyway; worst case is current behavior (slow wake), never a broken deploy.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
