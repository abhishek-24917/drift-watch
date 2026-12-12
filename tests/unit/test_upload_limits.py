"""Upload limits enforced during transfer/parse (not after full buffering)."""

import asyncio
import io

import pandas as pd
import pytest
from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.services.ingestion import IngestionError, read_upload, read_upload_capped


class FakeUpload:
    def __init__(self, data: bytes, filename: str = "x.csv", size: int | None = None) -> None:
        self._buf = io.BytesIO(data)
        self.filename = filename
        self.size = len(data) if size is None else size

    async def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)


def test_capped_read_aborts_over_limit() -> None:
    settings = Settings(max_upload_mb=1)
    big = b"x" * (2 * 1024 * 1024)
    with pytest.raises(IngestionError, match="exceeds"):
        asyncio.run(read_upload_capped(FakeUpload(big), settings))


def test_capped_read_rejects_declared_oversize_before_reading() -> None:
    settings = Settings(max_upload_mb=1)
    with pytest.raises(IngestionError, match="exceeds"):
        asyncio.run(read_upload_capped(FakeUpload(b"small", size=50 * 1024 * 1024), settings))


def test_csv_row_limit_enforced_during_parse() -> None:
    settings = Settings(max_rows=5, max_columns=10)
    frame = pd.DataFrame({"a": range(20)})
    with pytest.raises(IngestionError, match="Row count"):
        read_upload(frame.to_csv(index=False).encode(), "x.csv", settings)


def test_parquet_row_and_column_limits_from_metadata() -> None:
    settings = Settings(max_rows=5, max_columns=2)
    many_rows = pd.DataFrame({"a": range(20), "b": range(20)})
    with pytest.raises(IngestionError, match="Row count"):
        read_upload(many_rows.to_parquet(index=False), "x.parquet", settings)
    settings2 = Settings(max_rows=100, max_columns=2)
    many_cols = pd.DataFrame({"a": [1], "b": [2], "c": [3]})
    with pytest.raises(IngestionError, match="Column count"):
        read_upload(many_cols.to_parquet(index=False), "x.parquet", settings2)


def test_cell_cap_enforced_for_csv_and_parquet() -> None:
    frame = pd.DataFrame({"a": range(20), "b": range(20)})  # 40 cells
    settings = Settings(max_rows=100, max_columns=10, max_cells=10)
    with pytest.raises(IngestionError, match="Cell count"):
        read_upload(frame.to_csv(index=False).encode(), "x.csv", settings)
    with pytest.raises(IngestionError, match="Cell count"):
        read_upload(frame.to_parquet(index=False), "x.parquet", settings)
