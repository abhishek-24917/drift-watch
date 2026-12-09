# DriftWatch — see README.md for Windows/PowerShell equivalents.
.PHONY: up down test lint typecheck seed benchmark migrate

up:        ## docker compose up (app + Postgres)
	docker compose up --build

down:
	docker compose down -v

test:        ## pytest with coverage (services target >=85%)
	python -m pytest --cov=app --cov-report=term-missing

lint:
	python -m ruff check app tests
	python -m ruff format --check app tests

typecheck:
	python -m mypy app

migrate:     ## alembic upgrade head
	python -m alembic upgrade head

seed:        ## seeded public demo (Phase 10; stub until then)
	python scripts/seed_demo.py

benchmark:   ## detector benchmark harness (Phase 9; stub until then)
	python -m benchmarks.run_benchmarks
