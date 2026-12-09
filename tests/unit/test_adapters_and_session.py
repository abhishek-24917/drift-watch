"""Adapter stubs raise clearly pre-phase; session_scope commits/rolls back."""

import pytest
from app.adapters.evidently_adapter import cross_check_drift
from app.adapters.river_adapter import make_adwin
from app.config import Settings
from app.db.models import Project
from app.db.session import make_engine, make_session_factory, session_scope
from sqlalchemy import text


def test_adapters_not_yet_implemented() -> None:
    # Evidently adapter landed in Phase 1 (tested in test_evidently_crosscheck.py);
    # River adapter remains a Phase 4 stub.
    assert callable(cross_check_drift)
    with pytest.raises(NotImplementedError, match="Phase 4"):
        make_adwin()


def test_session_scope_commits() -> None:
    engine = make_engine(Settings(database_url="sqlite://"))
    from app.db.models import Base

    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        session.add(Project(name="demo", task_type="regression"))
    with session_scope(factory) as session:
        count = session.execute(text("SELECT COUNT(*) FROM projects")).scalar()
    assert count == 1
    engine.dispose()
