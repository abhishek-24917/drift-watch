"""Minimal ModelDriftWatch client (httpx only — ADR-013).

Typical pipeline use::

    client = ModelDriftWatchClient("http://localhost:8000", api_key="...")
    project = client.create_project("churn", task_type="binary")
    client.log_batch(project["id"], reference_frame, reference=True)
    result = client.log_batch(project["id"], current_frame)
    client.submit_labels(project["id"], result["batch_id"], labels_frame)
    recommendation = client.get_recommendation(project["id"])

Write endpoints require the ``X-API-Key`` header when the server is
configured with ``DRIFTWATCH_API_KEY`` (see README "Security notes").
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, cast

import httpx


class ModelDriftWatchError(RuntimeError):
    """The server returned an error envelope (or an unexpected status)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _frame_to_csv_bytes(frame: Any) -> bytes:
    """Accept a pandas DataFrame (duck-typed), a CSV path, or raw bytes."""
    if isinstance(frame, (bytes, bytearray)):
        return bytes(frame)
    if isinstance(frame, (str, Path)):
        return Path(frame).read_bytes()
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False)
    return buffer.getvalue().encode()


class ModelDriftWatchClient:
    """Thin synchronous client for the ModelDriftWatch REST API."""

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        api_key: str | None = None,
        *,
        http_client: httpx.Client | None = None,
        timeout: float = 120.0,
    ) -> None:
        self._api_key = api_key
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(base_url=base_url, timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> ModelDriftWatchClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- plumbing -------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        return {"X-API-Key": self._api_key} if self._api_key else {}

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        files: Any = None,
        data: Any = None,
        expected: tuple[int, ...] = (200,),
    ) -> Any:
        response = self._http.request(
            method, path, json=json, files=files, data=data, headers=self._headers()
        )
        if response.status_code not in expected:
            detail = response.text
            try:
                envelope = response.json()
                detail = envelope.get("error", {}).get("message", detail)
            except ValueError:
                pass
            raise ModelDriftWatchError(
                f"{method} {path} failed ({response.status_code}): {detail}",
                status_code=response.status_code,
            )
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    # -- projects -------------------------------------------------------
    def create_project(
        self, name: str, task_type: str = "regression", description: str | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name, "task_type": task_type}
        if description is not None:
            payload["description"] = description
        return cast(
            dict[str, Any],
            self._request("POST", "/api/v1/projects", json=payload, expected=(200, 201)),
        )

    def get_project(self, project_id: int) -> dict[str, Any]:
        return cast(dict[str, Any], self._request("GET", f"/api/v1/projects/{project_id}"))

    # -- data -----------------------------------------------------------
    def log_batch(
        self,
        project_id: int,
        frame: Any,
        *,
        reference: bool = False,
        filename: str | None = None,
        format: str = "csv",
    ) -> dict[str, Any]:
        """Upload a reference frame (``reference=True``) or a current batch.

        ``frame`` may be a DataFrame (serialized per ``format``: "csv" or
        "parquet"), a file path, or raw bytes (filename/extension preserved).
        """
        path = (
            f"/api/v1/projects/{project_id}/reference"
            if reference
            else f"/api/v1/projects/{project_id}/batches"
        )
        base_name = "reference" if reference else "batch"
        if isinstance(frame, (bytes, bytearray, str, Path)):
            payload = _frame_to_csv_bytes(frame)
            name = filename or (
                Path(frame).name if isinstance(frame, (str, Path)) else f"{base_name}.csv"
            )
            mime = "application/vnd.apache.parquet" if name.endswith(".parquet") else "text/csv"
        elif format == "parquet":
            try:
                buffer = io.BytesIO()
                frame.to_parquet(buffer, index=False)
                payload = buffer.getvalue()
            except ImportError as exc:
                raise ModelDriftWatchError(
                    "parquet upload needs pyarrow: pip install pyarrow, or use format='csv'"
                ) from exc
            name = filename or f"{base_name}.parquet"
            mime = "application/vnd.apache.parquet"
        elif format == "csv":
            payload = _frame_to_csv_bytes(frame)
            name = filename or f"{base_name}.csv"
            mime = "text/csv"
        else:
            raise ModelDriftWatchError(
                f"unsupported upload format {format!r} (use 'csv' or 'parquet')"
            )
        files = {"file": (name, payload, mime)}
        return cast(dict[str, Any], self._request("POST", path, files=files, expected=(200, 201)))

    def upload_reference(self, project_id: int, frame: Any) -> dict[str, Any]:
        return self.log_batch(project_id, frame, reference=True)

    def submit_label(
        self, project_id: int, batch_id: int, row_key: Any, label: Any
    ) -> dict[str, Any]:
        return self.submit_labels(project_id, batch_id, [(row_key, label)])

    def submit_labels(
        self,
        project_id: int,
        batch_id: int,
        labels: Any,
        *,
        filename: str = "labels.csv",
    ) -> dict[str, Any]:
        """Submit delayed ground truth: a DataFrame with row_key,label columns,
        raw CSV bytes/path, or an iterable of (row_key, label) pairs."""
        if isinstance(labels, Mapping):
            rows = list(labels.items())
            csv_bytes = _labels_to_csv(rows)
        elif isinstance(labels, (bytes, bytearray, str, Path)) or hasattr(labels, "to_csv"):
            csv_bytes = _frame_to_csv_bytes(labels)
        else:
            pairs: Iterable[tuple[Any, Any]] = labels
            csv_bytes = _labels_to_csv(list(pairs))
        files = {"file": (filename, csv_bytes, "text/csv")}
        return cast(
            dict[str, Any],
            self._request(
                "POST",
                f"/api/v1/projects/{project_id}/performance/labels",
                files=files,
                data={"batch_id": str(batch_id)},
                expected=(200, 201),
            ),
        )

    # -- recommendations --------------------------------------------------
    def get_recommendation(self, project_id: int) -> dict[str, Any] | None:
        return cast(
            dict[str, Any] | None,
            self._request("GET", f"/api/v1/projects/{project_id}/recommendation/latest"),
        )

    def list_alerts(self, project_id: int) -> list[dict[str, Any]]:
        return cast(
            list[dict[str, Any]], self._request("GET", f"/api/v1/projects/{project_id}/alerts")
        )


def _labels_to_csv(pairs: Iterable[tuple[Any, Any]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["row_key", "label"])
    for row_key, label in pairs:
        writer.writerow([row_key, label])
    return buffer.getvalue().encode()
