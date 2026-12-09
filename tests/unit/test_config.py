"""Config defaults — especially the security-critical model-upload gate."""

import pytest
from app.config import Settings


def test_model_upload_disabled_by_default() -> None:
    assert Settings().allow_model_upload is False


def test_model_upload_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRIFTWATCH_ALLOW_MODEL_UPLOAD", "true")
    assert Settings().allow_model_upload is True


def test_database_url_scheme_normalized_to_psycopg() -> None:
    # Render/Heroku-style URLs must resolve to the pinned psycopg v3 driver.
    assert Settings(database_url="postgresql://u:p@host:5432/db").database_url.startswith(
        "postgresql+psycopg://"
    )
    assert Settings(database_url="postgres://u:p@host/db").database_url.startswith(
        "postgresql+psycopg://"
    )
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"
    assert (
        Settings(database_url="postgresql+psycopg://u:p@h/db").database_url
        == "postgresql+psycopg://u:p@h/db"
    )


def test_cors_origins_parsing() -> None:
    settings = Settings(cors_origins="https://a.example, https://b.example")
    assert settings.cors_origin_list == ["https://a.example", "https://b.example"]
    assert Settings(cors_origins="").cors_origin_list == ["*"]
