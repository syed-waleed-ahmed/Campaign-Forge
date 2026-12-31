"""Tests for configuration loading and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from campaign_forge.config import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    Settings,
    apply_overrides,
    get_settings,
    isolated_settings,
    reload_settings,
)
from campaign_forge.exceptions import ConfigurationError


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {"_env_file": None, "groq_api_key": "k"}
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_defaults_are_sensible() -> None:
    settings = _settings()
    assert settings.base_url == DEFAULT_BASE_URL
    assert settings.model == DEFAULT_MODEL
    assert settings.max_workers >= 1
    assert settings.api_key == "k"


def test_openai_key_used_as_fallback() -> None:
    settings = Settings(_env_file=None, openai_api_key="oa")  # type: ignore[call-arg]
    assert settings.api_key == "oa"


def test_groq_key_takes_precedence() -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, groq_api_key="groq", openai_api_key="oa"
    )
    assert settings.api_key == "groq"


def test_missing_api_key_raises_only_on_access() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    # Construction must not raise (no import-time / construction-time side effects).
    with pytest.raises(ConfigurationError, match="No API key"):
        _ = settings.api_key


def test_log_level_is_normalised() -> None:
    assert _settings(log_level="debug").log_level == "DEBUG"


def test_invalid_log_level_rejected() -> None:
    with pytest.raises(ValidationError):
        _settings(log_level="verbose")


@pytest.mark.parametrize(
    "field,value",
    [("temperature", 3.0), ("max_tokens", 0), ("max_workers", 0)],
)
def test_out_of_range_values_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _settings(**{field: value})


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


def test_reload_settings_picks_up_environment_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CF_MODEL", "model-a")
    assert get_settings().model == "model-a"
    monkeypatch.setenv("CF_MODEL", "model-b")
    assert get_settings().model == "model-a"  # cached by design (CLI)
    assert reload_settings().model == "model-b"


def test_apply_overrides_validates_and_preserves_explicit_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CF_MODEL", raising=False)
    settings = Settings(_env_file=None, groq_api_key="k")  # type: ignore[call-arg]
    with pytest.raises(ConfigurationError, match="Invalid setting override"):
        apply_overrides(settings, {"max_workers": 0})
    updated = apply_overrides(settings, {"max_workers": 8})
    assert updated.max_workers == 8
    assert "max_workers" in updated.model_fields_set
    assert "model" not in updated.model_fields_set
    assert apply_overrides(settings, {}) is settings


def test_isolated_settings_read_nothing_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-owner-openai-0123456789abcdef")
    monkeypatch.setenv("CF_FALLBACK_PROVIDERS", "gemini")
    monkeypatch.setenv("CF_AGENT_OVERRIDES", '{"copywriter": {"provider": "gemini"}}')
    monkeypatch.setenv("CF_RESEARCH_TOOLS", "tavily")
    key = "gsk_" + "k" * 30
    settings = isolated_settings(provider="groq", groq_api_key=key)
    assert settings.secret_values() == (key,)
    assert settings.fallback_provider_names == () and settings.agent_overrides == {}
    assert settings.research_tool_names == ("wikipedia",)
    with pytest.raises(ConfigurationError, match="Invalid settings"):
        isolated_settings(max_tokens=0)
