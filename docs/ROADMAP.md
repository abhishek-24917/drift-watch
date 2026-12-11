# Roadmap

## Known limitations (issue-ready, tracked)

- **Single-process stream manager + report scheduler** — in-memory state per
  process; multi-worker deploys diverge.
  [#8](https://github.com/abhishek-24917/modeldriftwatch/issues/8)
- **Numeric-only challengers** — categorical features are dropped before
  River/LightGBM evaluation. [#9](https://github.com/abhishek-24917/modeldriftwatch/issues/9)
- **RETRAIN rule conservatism** — Elec2 case study: measured accuracy fell to
  0.549 yet recommendations stayed at INVESTIGATE.
  [#10](https://github.com/abhishek-24917/modeldriftwatch/issues/10)
- **Unmeasured Docker footprint** — image size and peak RAM unverified;
  512 MB free-tier fit is plausible but unproven.
  [#11](https://github.com/abhishek-24917/modeldriftwatch/issues/11)

## Next candidates (not committed)

- Per-project webhook URLs and channels (vs one global webhook).
- Categorical support in challengers (see #9).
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
- Complete the "How this was built" placeholders in the README.
- Create the `v0.2.0` tag/release from `CHANGELOG.md`.
