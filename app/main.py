"""FastAPI application factory.

Middleware: request-id propagation + structured JSON access logs.
Errors: consistent envelope ``{"error": {"code", "message", "request_id"}}``.
Routers are thin adapters over the services layer (no business logic here).
"""

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.health import router as health_router
from app.config import Settings, get_settings
from app.db.session import make_engine, make_session_factory

logger = logging.getLogger("driftwatch")


class JsonFormatter(logging.Formatter):
    """One-line JSON log records (request_id injected via record attribute)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
        }
        for field in ("method", "path", "status", "duration_ms"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


def _error_response(status_code: int, code: str, message: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "request_id": request_id}},
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    stop_event = None
    task = None
    settings: Settings | None = getattr(app.state, "settings", None)
    if settings is not None and settings.detected_worker_count() != settings.expected_workers:
        logger.warning(
            "worker-count mismatch: detected %s worker(s) via env, expected %s — "
            "stream manager and report scheduler are single-process per worker "
            "and will diverge across workers (issue #8)",
            settings.detected_worker_count(),
            settings.expected_workers,
            extra={"request_id": "startup"},
        )
    if settings is not None and settings.report_scheduler_enabled:
        import asyncio

        from app.services.reports.scheduler import run_scheduler

        stop_event = asyncio.Event()
        task = asyncio.create_task(run_scheduler(app.state.session_factory, settings, stop_event))
        app.state.report_scheduler_task = task
    yield
    if stop_event is not None:
        stop_event.set()
    if task is not None:
        task.cancel()
    engine = getattr(app.state, "engine", None)
    if engine is not None:
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()

    app = FastAPI(
        title="ModelDriftWatch",
        version=__version__,
        description=(
            "ML monitoring: data drift, prediction drift, concept-drift signals, and "
            "measured performance degradation — with explainable recommendations. "
            "Data drift is not accuracy loss; see docs/methodology.md."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings)
    app.state.session_factory = make_session_factory(app.state.engine)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=settings.cors_origin_list != ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_and_logging(
        request: Request, call_next: Callable[[Request], Awaitable[object]]
    ) -> object:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": getattr(response, "status_code", None),
                "duration_ms": duration_ms,
            },
        )
        response.headers["X-Request-ID"] = request_id  # type: ignore[attr-defined]
        # Security headers (Phase 10 hardening): no-sniff, no framing, minimal referrer.
        response.headers["X-Content-Type-Options"] = "nosniff"  # type: ignore[attr-defined]
        response.headers["X-Frame-Options"] = "DENY"  # type: ignore[attr-defined]
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"  # type: ignore[attr-defined]
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
        code = "http_error" if exc.status_code < 500 else "internal_error"
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return _error_response(exc.status_code, code, message, request_id)

    from app.optional import OptionalDependencyError

    @app.exception_handler(OptionalDependencyError)
    async def optional_dependency_handler(
        request: Request, exc: OptionalDependencyError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
        return _error_response(503, "optional_dependency_missing", str(exc), request_id)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed.",
                    "details": exc.errors(),
                    "request_id": request_id,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
        logger.exception("unhandled error", extra={"request_id": request_id})
        return _error_response(500, "internal_error", "Internal server error.", request_id)

    from app.api.batches import router as batches_router
    from app.api.benchmarks import router as benchmarks_router
    from app.api.challengers import router as challengers_router
    from app.api.datasets import router as datasets_router
    from app.api.drift_runs import router as drift_runs_router
    from app.api.model_versions import router as model_versions_router
    from app.api.performance import router as performance_router
    from app.api.projects import router as projects_router
    from app.api.recommendations import router as recommendations_router
    from app.api.reports import router as reports_router
    from app.api.stream import router as stream_router

    api_v1 = APIRouter(prefix="/api/v1")
    for _router in (
        projects_router,
        model_versions_router,
        datasets_router,
        batches_router,
        drift_runs_router,
        performance_router,
        stream_router,
        challengers_router,
        recommendations_router,
        reports_router,
        benchmarks_router,
    ):
        api_v1.include_router(_router)
    app.include_router(health_router)
    app.include_router(api_v1)

    from pathlib import Path

    frontend_dir = Path(__file__).parent / "static"
    if frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="static")

    return app


app = create_app()
