"""FastAPI dependencies: settings + DB session (overridable in tests)."""

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings


def get_app_settings(request: Request) -> Settings:
    """Return the settings bound to the app (factory-injected in tests)."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return settings


def require_api_key(request: Request) -> None:
    """Write-endpoint gate: enforced only when DRIFTWATCH_API_KEY is configured.

    Local dev without a configured key stays open (documented); any deployment
    that sets a key gets header enforcement on all mutating routes.
    """
    from fastapi import HTTPException

    settings = get_app_settings(request)
    if settings.api_key and request.headers.get("X-API-Key") != settings.api_key:
        raise HTTPException(status_code=403, detail="Missing or invalid X-API-Key header.")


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
