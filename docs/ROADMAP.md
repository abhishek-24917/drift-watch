# Roadmap & known limitations

## Known limitations

- **Single-process stream manager + report scheduler.** Multi-worker deploys
  are detected at startup (loud warning) and stream starts return 503 unless
  `DRIFTWATCH_REQUIRE_SINGLE_WORKER=false`; a shared-store design remains
  future work (mitigated in #8).
- **Peak RAM scales with frame size.** Measured 254–275 MB peak under the
  seeded-demo workload in Docker (image 1.53 GB; see `docs/deployment.md`) —
  fits a 512 MB tier for that workload, but very large batches/reports can
  exceed it (#11).
- **Challenger categoricals are capped.** Categorical features are one-hot
  encoded up to 50 distinct values per column; higher-cardinality columns are
  dropped by design (#9).

Fixed limitation history lives in `CHANGELOG.md`, the closed issues #8–#11,
and their PRs (#18–#22).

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

## Owner TODO

- ~~Deploy the durable demo and fill `<LIVE_URL>` / `<DEMO_GIF>` in the README~~
  — done 2026-12-12: live at https://modeldriftwatch.onrender.com (Render +
  Neon external Postgres), seeded demo verified (RETRAIN/CRITICAL).
