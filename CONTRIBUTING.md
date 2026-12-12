# Contributing

Thanks for considering a contribution. This is a portfolio-grade codebase: small, explicit changes with tests are preferred over clever ones.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,all]"

cp .env.example .env   # contains a throwaway dev API key for local runs
make up                # or: modeldriftwatch db upgrade && modeldriftwatch serve
```

## Before opening a PR

Run the same gates CI runs — all must pass:

```bash
make lint        # ruff check + format check (matches CI)
make typecheck   # mypy strict on modeldriftwatch/app + client
make test        # pytest with coverage; the 85% floor in pyproject is a hard gate
make benchmark   # only if you touch detectors (regenerates benchmarks/results/)
```

Rules of thumb:

- **Conventional Commits**, one logical change per commit, tests in the same
  commit (or the immediately following one).
- **Never weaken tests, lint rules, or the coverage floor** to make something pass — fix root causes.
- New heavy dependencies need an ADR in `docs/decisions.md` justifying them.
- Keep the security posture: auth fails closed, model upload stays off by
  default, no secrets in the repo.
- Every number in docs must come from a command you actually ran, with
  output saved in the repo (e.g. `benchmarks/results/`).

## What to work on

See `docs/ROADMAP.md` for known limitations and future work (linked issues).
Bugs and documentation fixes are always welcome.

## Reporting issues

Use the issue templates. For security vulnerabilities, follow
`SECURITY.md` instead of opening a public issue.
