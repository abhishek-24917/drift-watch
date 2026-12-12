# Roadmap

## Known limitations (issue-ready, tracked)

- ~~**Single-process stream manager + report scheduler**~~ — mitigated
  2026-12-12 (issue #8): multi-worker deployments are detected at startup
  (loud warning) and stream starts return 503 unless
  `DRIFTWATCH_REQUIRE_SINGLE_WORKER=false`. A shared-store design remains
  future work; the guard makes divergence explicit instead of silent.
  [#8](https://github.com/abhishek-24917/modeldriftwatch/issues/8)
- ~~**Numeric-only challengers**~~ — fixed 2026-12-12 (issue #9): categorical features are one-hot encoded (cap 50 levels) into the challenger dataset.
  [#9](https://github.com/abhishek-24917/modeldriftwatch/issues/9)
- ~~**RETRAIN rule conservatism**~~ — fixed 2026-12-12 (issue #10): root causes were delayed-label evaluation targeting the unlabeled newest batch, and quality schema checks firing R3 on non-feature columns. Elec2 rerun: RETRAIN in 28/34 evaluations.
  [#10](https://github.com/abhishek-24917/modeldriftwatch/issues/10)
- ~~**Unmeasured Docker footprint**~~ — measured 2026-12-12 (issue #11):
  image 1.53 GB (CI), peak RAM 254–275 MB under the seeded-demo workload in
  Docker; fits a 512 MB tier for that workload (see `docs/deployment.md`).
  [#11](https://github.com/abhishek-24917/modeldriftwatch/issues/11)

## Next candidates (not committed)

- Per-project webhook URLs and channels (vs one global webhook).
- Multi-seed / multi-delay reruns of the Elec2 case study, plus a second
  dataset with documented drift for comparison.
- Background (queued) batch analysis instead of synchronous uploads for very
  large frames.
- Coverage badge once a real reporting service is wired up (intentionally
  omitted until then — no badge theater).
- PyPI publication of `modeldriftwatch` (owner decision; name checked free
  on PyPI 2026-12-11, but availability is not guaranteed until published).

## Owner TODOs before v0.2.0 is announced

- ~~Rename the GitHub repo `drift-watch` → `modeldriftwatch`~~ — done
  2026-12-11 (owner-authorized); URLs updated in pyproject/README/ROADMAP and
  the new Pages URL verified live (200).
- Fill `<LIVE_URL>` / `<DEMO_GIF>` in the README after deploying a durable demo.
- ~~Complete the "How this was built" placeholders in the README~~ — owner
  removed the section entirely instead (2026-12-12, commit `4eefe17`).
- ~~Create the `v0.2.0` tag/release from `CHANGELOG.md`~~ — done 2026-12-11
  (tag moved to the version-aligned commit in PR #22).
