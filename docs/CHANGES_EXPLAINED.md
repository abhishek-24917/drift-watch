# Changes explained — what changed in each phase, and why

Written so the owner can explain every change in their own words.
Each phase was one branch off `main`, small Conventional Commits, one PR.

## Phase 0 — Baseline (`chore/baseline`, PR #1)
Measured before touching anything: 102 tests passing, 87.69% coverage, mypy
clean, benchmarks rerun in ~21s with identical numbers. The one red check was
`ruff check .` failing on notebook cells — fixed by excluding `notebooks/`
(CI had only ever linted `app`/`tests`), so the repo-wide check is honest.
Docker wasn't available locally; that's recorded as a gap, not a pass.

## Phase 1 — Metadata and rename (`chore/metadata-rename`, PR #2)
"DriftWatch" already exists on PyPI/GitHub, so the project became
**ModelDriftWatch** — checked free on PyPI (404) with 0 GitHub name matches,
while alternatives like driftlens/driftguard were taken. Renamed the package,
README/UI titles, report template, and Render/Compose service names, and
filled in real authors/URLs/keywords/classifiers. Deliberately kept the `app`
package dir and `DRIFTWATCH_` env prefix so existing deployments don't break.
The GitHub repo rename itself is left as manual steps for the owner (ADR-011).

## Phase 2 — Lighter install (`refactor/optional-deps`, PR #3)
river/evidently/lightgbm were hard dependencies even though core monitoring
never imports them at startup. They moved to extras (`[streaming]`,
`[reports]`, `[challengers]`, `[all]`); using a feature without its library
now returns HTTP 503 with the exact install command instead of a cryptic
500/`ImportError`. Proved two ways: an import-blocking test, and a real
base-only venv where all three libraries are absent yet the full core flow
(project → reference → batch → recommendation) works. Docker image size and
peak RAM could not be measured (no Docker here) — recorded as a TODO with a
~215 MB idle-RSS local proxy, not presented as a Docker fact.

## Phase 3 — Client SDK and CLI (`feat/client-sdk`, PR #4)
Previously, feeding the tool from a real pipeline meant hand-rolled HTTP and
file uploads. Added a small httpx-only client (`create_project`,
`log_batch(reference=...)`, `submit_labels`, `get_recommendation`) and an
argparse CLI (`modeldriftwatch ...`) — argparse over Typer because Typer only
exists transitively via Evidently and a base install shouldn't depend on it
(ADR-013). `examples/pipeline_integration.py` shows the scheduled-job shape:
score → log → (later) submit delayed labels → re-read recommendation.
Tests run the SDK/CLI against the real app, including the API-key flow.

## Phase 4 — Webhook alerts (`feat/alerts`, PR #5)
Recommendations existed, but nothing notified anyone. Now, when a
recommendation *escalates* to INVESTIGATE/RETRAIN, the app POSTs a
Slack-compatible JSON payload (optional HMAC signature, retries with backoff,
cooldown dedupe so the same state doesn't re-alert). Every delivery attempt
is persisted (`sent`/`failed`/`suppressed`, attempts, last error — migration
0008) and listed in the UI; a failing webhook can never fail the
recommendation write that triggered it. Config is env-only, documented in
`.env.example` with no real secrets.

## Phase 5 — Real-data case study (`docs/case-study`, PR #6)
All prior evidence was synthetic, so we ran the real Elec2 electricity stream:
frozen baseline, 36 batches, labels delayed by 2 batches. Measured honestly:
prediction drift fired before dataset drift; accuracy fell 0.905 → 0.549,
yet the recommendation never passed INVESTIGATE — written up as a limitation
(issue #10), not spun. The run also exposed a real bug — binary labels from
CSV are strings and crashed sklearn's `pos_label` handling — fixed in
`compute_metrics` with a regression test. Script, raw CSV/JSON outputs,
figures, and notebook live in `docs/case-study/` so every number is checkable.

## Phase 6 — Durable demo (`chore/demo`, PR #7)
The demo sat on a free Postgres that expires after 30 days. Documented two
durable paths that need no code changes: SQLite file mode (single-node;
proved by a restart-persistence test) and pointing
`DRIFTWATCH_DATABASE_URL` at an external free Postgres. Added a Playwright
screenshot script, but Playwright isn't installed here — it prints
instructions and fabricates nothing. README gained `<LIVE_URL>`/`<DEMO_GIF>`
placeholders for the owner to fill after deploying.

## Phase 7 — CI and README (`docs/readme-ci`, PR #12)
CI gained a Python 3.11–3.13 matrix (installing `.[dev,all]`, since `[dev]`
alone no longer includes the ML extras the suite needs), a base-install job
proving the light install works, and a Docker build job that reports image
size where Docker exists. README was rewritten to the required structure —
benchmark and case-study numbers copied from saved results, honest
limitations, security notes — with "How this was built" left as `<ME: ...>`
placeholders for the owner to complete truthfully. `CHANGELOG.md` is
tag-ready for v0.2.0; limitations became GitHub issues #8–#11, linked from
`docs/ROADMAP.md`.

## Phase 8 — Interview prep (`docs/learning`)
This doc, plus `docs/interview-prep.md`: for KS, PSI, chi-square,
Benjamini–Hochberg, effect-size gating, bootstrap CIs, ADWIN/DDM, the
recommendation engine, and the security choices — plain-language explanation,
exact file/function, why that choice over alternatives, and five likely
questions with model answers. Read it, then re-explain each section out loud
without looking; the answers only count if you can say them yourself.
