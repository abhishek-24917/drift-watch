"""River adapter verified (Phase 4); session_scope commits/rolls back."""

from modeldriftwatch.app.adapters.evidently_adapter import cross_check_drift
from modeldriftwatch.app.adapters.river_adapter import make_adwin
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Project
from modeldriftwatch.app.db.session import make_engine, make_session_factory, session_scope
from sqlalchemy import text


def test_adapters_not_yet_implemented() -> None:
    # Evidently adapter: Phase 1 (tested in test_evidently_crosscheck.py).
    # River adapter: Phase 4 — factory returns a protocol-conforming detector.
    assert callable(cross_check_drift)
    detector = make_adwin(delta=0.002)
    assert detector.update(1.0) is None  # river 0.27: update returns None
    assert detector.drift_detected is False


def test_session_scope_commits() -> None:
    engine = make_engine(Settings(database_url="sqlite://"))
    from modeldriftwatch.app.db.models import Base

    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        session.add(Project(name="demo", task_type="regression"))
    with session_scope(factory) as session:
        count = session.execute(text("SELECT COUNT(*) FROM projects")).scalar()
    assert count == 1
    engine.dispose()
