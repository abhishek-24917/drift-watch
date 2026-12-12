## Summary
Closes the measurement half of issue #11: the Docker CI job now measures peak container RAM under the seeded-demo workload.

## What changed
- `docker-build` job gains a measurement step: boots `modeldriftwatch:ci` with `DRIFTWATCH_DATABASE_URL=sqlite:////app/data/demo.db`, runs alembic + `seed_demo.py --force` + uvicorn in-container, polls `docker stats` every 0.5s, prints `RAM_AFTER_SEED_MB` / `PEAK_RAM_MB`, and always removes the container.
- Numbers will be recorded in `docs/deployment.md` from the CI log of this PR (follow-up commit on this branch) before merge.

## How I verified
- Workflow YAML parses; the embedded Python step compiles (extracted and `compile()`d locally).
- `ruff check .` clean.
- Real measurement comes from this PR's CI run — peak value quoted in the follow-up docs commit, not estimated here.

## Risks
Seed duration inside the container is bounded by the health-wait loop (150 × 2s); if seeding ever exceeds that, the step prints RAM figures anyway and the health check reports failure visibly in the log.

## Follow-ups
Record measured peak in deployment.md; close #11 with the numbers.

---
Generated with [Muse Ember](https://opencode.ai) (OpenCode), using the standard co-author trailer on commits.
