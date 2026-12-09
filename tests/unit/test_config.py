"""Config defaults — especially the security-critical model-upload gate."""

import pytest
from app.config import Settings


def test_model_upload_disabled_by_default() -> None:
    assert Settings().allow_model_upload is False


def test_model_upload_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRIFTWATCH_ALLOW_MODEL_UPLOAD", "true")
    assert Settings().allow_model_upload is True


def test_cors_origins_parsing() -> None:
    settings = Settings(cors_origins="https://a.example, https://b.example")
    assert settings.cors_origin_list == ["https://a.example", "https://b.example"]
    assert Settings(cors_origins="").cors_origin_list == ["*"]
