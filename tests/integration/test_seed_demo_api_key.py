"""Seed script must work when DRIFTWATCH_API_KEY is configured (live-deploy bug).

The boot CMD runs `seed_demo.py --if-needed || true`; with an API key set,
the seeder's writes returned 403 and the demo silently never seeded.
"""

import os
import subprocess
import sys
from pathlib import Path


def test_seed_demo_with_api_key_configured(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db_url = f"sqlite:///{tmp_path / 'seed.db'}"
    env = {
        **os.environ,
        "DRIFTWATCH_DATABASE_URL": db_url,
        "DRIFTWATCH_API_KEY": "test-seed-key",
        "DRIFTWATCH_STORAGE_DIR": str(tmp_path / "store"),
    }
    # Migrations first (the Docker CMD does this before seeding).
    from modeldriftwatch.app.config import Settings
    from modeldriftwatch.app.db.models import Base
    from modeldriftwatch.app.db.session import make_engine

    engine = make_engine(Settings(database_url=db_url))
    Base.metadata.create_all(engine)
    engine.dispose()

    repo_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, str(repo_root / "scripts" / "seed_demo.py"), "--force"],
        capture_output=True,
        text=True,
        timeout=600,
        env=env,
        cwd=repo_root,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "Demo seed complete" in result.stdout

    from modeldriftwatch.app.db.models import Project
    from modeldriftwatch.app.db.session import make_session_factory

    engine = make_engine(Settings(database_url=db_url))
    session = make_session_factory(engine)()
    try:
        names = [p.name for p in session.query(Project).all()]
    finally:
        session.close()
        engine.dispose()
    assert names == ["demo-electricity"]
