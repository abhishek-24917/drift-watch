"""Client SDK + CLI exercised against the real FastAPI app (TestClient)."""

import io
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from modeldriftwatch.app.main import create_app
from modeldriftwatch.client import ModelDriftWatchClient, ModelDriftWatchError
from modeldriftwatch.client.cli import main as cli_main


def _frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    reference = pd.DataFrame(
        {
            "row_key": range(200),
            "temperature": [float(i) for i in range(200)],
            "prediction": [float(i * 2) for i in range(200)],
            "target": [float(i * 2) for i in range(200)],
        }
    )
    current = reference.copy()
    current["temperature"] = current["temperature"] + 50.0
    return reference, current


@pytest.fixture()
def sdk_client(client: TestClient) -> ModelDriftWatchClient:
    return ModelDriftWatchClient(http_client=client)


def test_sdk_full_flow(sdk_client: ModelDriftWatchClient) -> None:
    project = sdk_client.create_project("sdk-proj", task_type="regression")
    pid = project["id"]
    assert sdk_client.get_project(pid)["name"] == "sdk-proj"

    reference, current = _frames()
    ref_out = sdk_client.log_batch(pid, reference, reference=True)
    assert ref_out["row_count"] == 200

    batch_out = sdk_client.log_batch(pid, current)
    assert batch_out["batch_id"] > 0

    labels = current[["row_key", "target"]].rename(columns={"target": "label"})
    submitted = sdk_client.submit_labels(pid, batch_out["batch_id"], labels)
    assert submitted["matched"] == 200

    # Single-label convenience wrapper.
    single = sdk_client.submit_label(pid, batch_out["batch_id"], 0, 0.0)
    assert single["matched"] == 1

    recommendation = sdk_client.get_recommendation(pid)
    assert recommendation is not None
    assert recommendation["action"] in {
        "NO_ACTION",
        "MONITOR",
        "INVESTIGATE",
        "COLLECT_LABELS",
        "RETRAIN",
    }
    alerts = sdk_client.list_alerts(pid)
    assert isinstance(alerts, list)
    assert all("level" in alert for alert in alerts)


def test_sdk_error_surfaces_server_message(sdk_client: ModelDriftWatchClient) -> None:
    with pytest.raises(ModelDriftWatchError) as excinfo:
        sdk_client.get_project(99999)
    assert excinfo.value.status_code == 404
    assert "not found" in str(excinfo.value).lower()


def test_sdk_api_key_flow(tmp_path) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'key.db'}",
        storage_dir=tmp_path / "store",
        api_key="test-secret",
        auth_disabled=False,
        allow_model_upload=False,
    )
    keyed_app = create_app(settings)
    Base.metadata.create_all(keyed_app.state.engine)
    with TestClient(keyed_app) as raw:
        no_key = ModelDriftWatchClient(http_client=raw)
        with pytest.raises(ModelDriftWatchError) as excinfo:
            no_key.create_project("blocked")
        assert excinfo.value.status_code == 401

        with_key = ModelDriftWatchClient(http_client=raw, api_key="test-secret")
        created = with_key.create_project("allowed")
        assert created["name"] == "allowed"
    Base.metadata.drop_all(keyed_app.state.engine)
    keyed_app.state.engine.dispose()


def test_cli_roundtrip(client: TestClient, tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    assert cli_main(["create-project", "cli-proj", "--task-type", "regression"], client) == 0
    project = json.loads(capsys.readouterr().out)
    pid = project["id"]

    reference, current = _frames()
    ref_csv = tmp_path / "ref.csv"
    reference.to_csv(ref_csv, index=False)
    batch_csv = tmp_path / "batch.csv"
    current.to_csv(batch_csv, index=False)

    assert (
        cli_main(["upload-reference", "--project", str(pid), "--file", str(ref_csv)], client) == 0
    )
    capsys.readouterr()
    assert cli_main(["log-batch", "--project", str(pid), "--file", str(batch_csv)], client) == 0
    batch_out = json.loads(capsys.readouterr().out)

    labels_csv = tmp_path / "labels.csv"
    current[["row_key", "target"]].rename(columns={"target": "label"}).to_csv(
        labels_csv, index=False
    )
    assert (
        cli_main(
            [
                "submit-labels",
                "--project",
                str(pid),
                "--batch-id",
                str(batch_out["batch_id"]),
                "--file",
                str(labels_csv),
            ],
            client,
        )
        == 0
    )
    submitted = json.loads(capsys.readouterr().out)
    assert submitted["matched"] == 200

    assert cli_main(["recommendation", "--project", str(pid)], client) == 0
    recommendation = json.loads(capsys.readouterr().out)
    assert recommendation["project_id"] == pid


def test_cli_unknown_project_exits_nonzero(client: TestClient, capsys) -> None:  # type: ignore[no-untyped-def]
    assert cli_main(["get-project", "--project", "424242"], client) == 1
    assert "error" in capsys.readouterr().err.lower()


def test_sdk_accepts_csv_bytes(sdk_client: ModelDriftWatchClient) -> None:
    project = sdk_client.create_project("bytes-proj")
    reference, current = _frames()
    ref_bytes = reference.to_csv(index=False).encode()
    assert (
        sdk_client.upload_reference(project["id"], io.BytesIO(ref_bytes).read())["row_count"] == 200
    )
    out = sdk_client.log_batch(project["id"], current.to_csv(index=False).encode())
    assert out["row_count"] == 200


def test_sdk_labels_with_commas_and_parquet_upload(sdk_client: ModelDriftWatchClient) -> None:
    project = sdk_client.create_project("fmt-proj", task_type="regression")
    pid = project["id"]
    reference, current = _frames()
    reference["row_key"] = [f"r,{i}" for i in range(len(reference))]
    current["row_key"] = reference["row_key"]
    # Parquet DataFrame upload (format="parquet").
    ref_out = sdk_client.log_batch(pid, reference, reference=True, format="parquet")
    assert ref_out["row_count"] == 200
    batch_out = sdk_client.log_batch(pid, current, format="parquet")
    assert batch_out["row_count"] == 200
    # Labels whose row_keys contain commas must round-trip via csv quoting.
    pairs = [(f"r,{i}", float(i * 2)) for i in range(200)]
    submitted = sdk_client.submit_labels(pid, batch_out["batch_id"], pairs)
    assert submitted["matched"] == 200
