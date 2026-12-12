"""FastAPI dependencies: settings + DB session (overridable in tests)."""

import secrets
from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from modeldriftwatch.app.config import Settings, get_settings


def get_app_settings(request: Request) -> Settings:
    """Return the settings bound to the app (factory-injected in tests)."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return settings


def require_api_key(request: Request) -> None:
    """Write-endpoint gate — fail closed.

    Mutating routes are rejected (401) when no key is presented or the key
    is wrong. If no key is configured at all, writes are rejected too,
    unless the operator explicitly opted into local-dev mode with
    ``DRIFTWATCH_AUTH_DISABLED=true``.
    """
    settings = get_app_settings(request)
    if settings.auth_disabled:
        return
    if not settings.api_key:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=401,
            detail=(
                "API key is not configured on this deployment; set "
                "DRIFTWATCH_API_KEY, or DRIFTWATCH_AUTH_DISABLED=true for local development."
            ),
        )
    from fastapi import HTTPException

    presented = request.headers.get("X-API-Key") or ""
    if not secrets.compare_digest(presented, settings.api_key):
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key header.")


def get_db(request: Request) -> Generator[Session, None, None]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
