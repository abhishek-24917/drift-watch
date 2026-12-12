# syntax=docker/dockerfile:1
# Multi-stage, non-root. Python 3.12 is the canonical runtime (widest ML wheel coverage);
# local dev on 3.13 is supported for the core stack (see docs/decisions.md ADR-001).
FROM python:3.12-slim AS builder
WORKDIR /build
COPY pyproject.toml README.md ./
COPY app ./app
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir ".[all]"

FROM python:3.12-slim AS runtime
RUN groupadd --system appuser && useradd --system --gid appuser appuser
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY pyproject.toml README.md ./
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts ./scripts
COPY benchmarks/results ./benchmarks/results
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN mkdir -p data/storage && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT','8000'))"
# Migrate, optionally restore the seeded demo (free-tier filesystems are ephemeral),
# then serve. DRIFTWATCH_SEED_DEMO=true enables the boot-time restore.
CMD ["sh", "-c", "ok=0; for i in $(seq 1 30); do python -m alembic upgrade head && ok=1 && break; echo 'database not ready; retrying migrations in 5s...'; sleep 5; done; [ $ok = 1 ] || exit 1; if [ \"$DRIFTWATCH_SEED_DEMO\" = \"true\" ]; then python scripts/seed_demo.py --if-needed || true; fi; uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
