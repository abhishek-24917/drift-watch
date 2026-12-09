"""FastAPI dependencies: settings + DB session (overridable in tests)."""

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings


def get_app_settings(request: Request) -> Settings:
    """Return the settings bound to the app (factory-injected in tests)."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return settings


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
