"""Base install must work without river/evidently/lightgbm (ADR-012).

Runs a subprocess that blocks the three optional libraries, then exercises
core flow (project → reference → batch → recommendation) and checks that
optional features fail with a clear install hint instead of ImportError.
"""

import subprocess
import sys
import textwrap

BLOCK_AND_RUN_CORE = textwrap.dedent(
    """
    import io, sys, tempfile
    from pathlib import Path

    for lib in ("river", "evidently", "lightgbm"):
        sys.modules[lib] = None  # any import of these now raises ImportError

    import pandas as pd
    from fastapi.testclient import TestClient

    from modeldriftwatch.app.config import Settings
    from modeldriftwatch.app.db.models import Base
    from modeldriftwatch.app.main import create_app

    tmp = Path(tempfile.mkdtemp())
    settings = Settings(database_url=f"sqlite:///{tmp}/t.db", storage_dir=tmp / "store")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        pid = c.post("/api/v1/projects", json={"name": "base-p", "task_type": "regression"}).json()["id"]
        ref = pd.DataFrame({"temperature": range(200), "prediction": [float(i) for i in range(200)],
                            "target": [float(i) for i in range(200)]})
        buf = io.BytesIO(); ref.to_csv(buf, index=False)
        r = c.post(f"/api/v1/projects/{pid}/reference", files={"file": ("ref.csv", buf.getvalue(), "text/csv")})
        assert r.status_code == 201, r.text
        cur = ref.copy(); cur["temperature"] = cur["temperature"] + 50
        buf = io.BytesIO(); cur.to_csv(buf, index=False)
        r = c.post(f"/api/v1/projects/{pid}/batches", files={"file": ("cur.csv", buf.getvalue(), "text/csv")})
        assert r.status_code == 201, r.text
        rec = c.get(f"/api/v1/projects/{pid}/recommendation/latest")
        assert rec.status_code == 200 and rec.json() is not None, rec.text
        # Optional feature without its extra: clear 503, not a 500 traceback.
        r = c.post(f"/api/v1/projects/{pid}/simulate", json={"scenario": "sudden_covariate"})
        assert r.status_code == 503, r.text
        assert "modeldriftwatch[streaming]" in r.text, r.text
    print("CORE_OK_WITHOUT_OPTIONALS")
    """
)

ADAPTER_ERROR = textwrap.dedent(
    """
    import sys
    for lib in ("river", "evidently", "lightgbm"):
        sys.modules[lib] = None
    failures = []
    try:
        from modeldriftwatch.app.adapters.river_adapter import make_adwin
        make_adwin()
    except Exception as exc:  # noqa: BLE001 - asserting on the message
        failures.append(str(exc))
    try:
        from modeldriftwatch.app.adapters.evidently_adapter import cross_check_ks_pvalues
        import pandas as pd
        cross_check_ks_pvalues(pd.DataFrame({"a": [1]}), pd.DataFrame({"a": [1]}))
    except Exception as exc:  # noqa: BLE001
        failures.append(str(exc))
    try:
        from modeldriftwatch.app.services.incremental.lgbm_challenger import train_window_challenger
        import pandas as pd
        train_window_challenger(pd.DataFrame({"a": [1.0]}), [1.0], "regression")
    except Exception as exc:  # noqa: BLE001
        failures.append(str(exc))
    joined = "\\n".join(failures)
    assert "modeldriftwatch[streaming]" in joined, joined
    assert "modeldriftwatch[reports]" in joined, joined
    assert "modeldriftwatch[challengers]" in joined, joined
    assert "No module named" not in joined, joined
    print("CLEAR_ERRORS_OK")
    """
)


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=300, check=False
    )


def test_core_flow_works_with_optional_libraries_blocked() -> None:
    result = _run(BLOCK_AND_RUN_CORE)
    assert "CORE_OK_WITHOUT_OPTIONALS" in result.stdout, result.stdout + result.stderr


def test_optional_adapters_give_clear_install_hints() -> None:
    result = _run(ADAPTER_ERROR)
    assert "CLEAR_ERRORS_OK" in result.stdout, result.stdout + result.stderr
