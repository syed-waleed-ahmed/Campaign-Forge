"""Tests for the resilient LLM client wrapper."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from openai import APIConnectionError, OpenAIError

from campaign_forge.agents import ManagerAgent
from campaign_forge.config import AgentRoute, Settings
from campaign_forge.exceptions import ConfigurationError, LLMError
from campaign_forge.llm import LLMClient
from campaign_forge.models import CampaignBrief, CopyContent
from campaign_forge.providers.retry import retry_after_seconds

from .conftest import MANAGER_TEXT


class _Message:
    def __init__(self, content: str | None) -> None:
        self.content = content


class _Choice:
    def __init__(self, content: str | None, *, finish_reason: str = "stop") -> None:
        self.message = _Message(content)
        self.finish_reason = finish_reason


class _Response:
    def __init__(
        self, content: str | None, *, choices: bool = True, finish_reason: str = "stop"
    ) -> None:
        self.choices = [_Choice(content, finish_reason=finish_reason)] if choices else []


class _FakeCompletions:
    def __init__(self, responder: Callable[[dict[str, Any]], _Response]) -> None:
        self._responder = responder

    def create(self, **kwargs: Any) -> _Response:
        return self._responder(kwargs)


class _FakeChat:
    def __init__(self, responder: Callable[[dict[str, Any]], _Response]) -> None:
        self.completions = _FakeCompletions(responder)


class FakeOpenAI:
    """Minimal stand-in for the OpenAI client used to drive LLMClient tests."""

    def __init__(self, responder: Callable[[dict[str, Any]], _Response]) -> None:
        self.chat = _FakeChat(responder)


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {"_env_file": None, "groq_api_key": "k", "max_retries": 2}
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _transient_error() -> APIConnectionError:
    return APIConnectionError(request=httpx.Request("POST", "http://test"))


def test_complete_returns_content() -> None:
    client = LLMClient(_settings(), client=FakeOpenAI(lambda _: _Response("  hello  ")))  # type: ignore[arg-type]
    assert client.complete("sys", "user") == "hello"


def test_a_known_vendor_gets_its_own_key() -> None:
    settings = _settings(
        groq_api_key="groq-key", openai_api_key="openai-key", base_url="https://api.openai.com/v1"
    )
    assert LLMClient(settings).provider._client.api_key == "openai-key"
    # CF_BASE_URL is Groq's by default, and an OpenAI key must not be sent there.
    only_openai = _settings(groq_api_key=None, openai_api_key="openai-key")
    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        LLMClient(only_openai)


def test_json_mode_sets_response_format() -> None:
    captured: dict[str, Any] = {}

    def responder(kwargs: dict[str, Any]) -> _Response:
        captured.update(kwargs)
        return _Response('{"ok": true}')

    client = LLMClient(_settings(), client=FakeOpenAI(responder))  # type: ignore[arg-type]
    client.complete("sys", "user", json_mode=True)
    assert captured["response_format"] == {"type": "json_object"}


def test_empty_response_raises() -> None:
    client = LLMClient(_settings(), client=FakeOpenAI(lambda _: _Response("   ")))  # type: ignore[arg-type]
    with pytest.raises(LLMError, match="empty"):
        client.complete("sys", "user")


def test_no_choices_raises() -> None:
    client = LLMClient(  # type: ignore[arg-type]
        _settings(), client=FakeOpenAI(lambda _: _Response(None, choices=False))
    )
    with pytest.raises(LLMError, match="no choices"):
        client.complete("sys", "user")


def test_truncated_response_raises() -> None:
    def responder(_: dict[str, Any]) -> _Response:
        return _Response("half a sentence that got cut", finish_reason="length")

    client = LLMClient(_settings(), client=FakeOpenAI(responder))  # type: ignore[arg-type]
    with pytest.raises(LLMError, match="truncated"):
        client.complete("sys", "user")


def test_retries_transient_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    attempts = {"n": 0}

    def responder(_: dict[str, Any]) -> _Response:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise _transient_error()
        return _Response("recovered")

    client = LLMClient(_settings(max_retries=3), client=FakeOpenAI(responder))  # type: ignore[arg-type]
    assert client.complete("sys", "user") == "recovered"
    assert attempts["n"] == 3


def test_retries_exhausted_wraps_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    attempts = {"n": 0}

    def responder(_: dict[str, Any]) -> _Response:
        attempts["n"] += 1
        raise _transient_error()

    client = LLMClient(_settings(max_retries=2), client=FakeOpenAI(responder))  # type: ignore[arg-type]
    with pytest.raises(LLMError):
        client.complete("sys", "user")
    assert attempts["n"] == 3  # initial try + 2 retries


def test_permanent_error_not_retried() -> None:
    attempts = {"n": 0}

    def responder(_: dict[str, Any]) -> _Response:
        attempts["n"] += 1
        raise OpenAIError("permanent boom")

    client = LLMClient(_settings(max_retries=5), client=FakeOpenAI(responder))  # type: ignore[arg-type]
    with pytest.raises(LLMError):
        client.complete("sys", "user")
    assert attempts["n"] == 1  # not retried


class _FakeResponse:
    def __init__(self, headers: dict[str, str]) -> None:
        self.headers = headers


def test_retry_after_from_header() -> None:
    exc = OpenAIError("rate limited")
    exc.response = _FakeResponse({"retry-after": "7"})  # type: ignore[attr-defined]
    assert retry_after_seconds(exc) == 7.0


def test_retry_after_parsed_from_message() -> None:
    exc = Exception("Rate limit reached. Please try again in 5.66s. Upgrade for more.")
    assert retry_after_seconds(exc) == 5.66


def test_retry_after_absent_returns_none() -> None:
    assert retry_after_seconds(Exception("generic failure")) is None
    assert retry_after_seconds(None) is None


def test_per_agent_overrides_reach_the_request(
    sample_brief: CampaignBrief, sample_copy: CopyContent
) -> None:
    route = AgentRoute(max_tokens=1500, model="big-model", temperature=0.2)
    requests: list[dict[str, Any]] = []

    def responder(kwargs: dict[str, Any]) -> _Response:
        requests.append(kwargs)
        return _Response(MANAGER_TEXT)

    llm = LLMClient(_settings(agent_overrides={"manager": route}), client=FakeOpenAI(responder))  # type: ignore[arg-type]
    ManagerAgent(llm).run(sample_brief, "research", sample_copy, ["p1"])
    sent = requests[0]
    assert (sent["max_tokens"], sent["model"], sent["temperature"]) == (1500, "big-model", 0.2)
    assert llm.for_agent("manager").model == "big-model"
    assert llm.for_agent("research") is llm  # no override -> same client
    assert llm.complete_with_usage("s", "u").usage.complete is False
    assert llm.provider.name == "groq"


def test_provider_overrides_are_ignored_with_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _settings(agent_overrides={"manager": AgentRoute(provider="gemini")})
    llm = LLMClient(settings, client=FakeOpenAI(lambda _kwargs: _Response("x")))  # type: ignore[arg-type]
    logger = logging.getLogger("campaign_forge")
    logger.addHandler(caplog.handler)
    try:
        view = llm.for_agent("manager")
    finally:
        logger.removeHandler(caplog.handler)
    assert view is not llm and view.model == settings.model
    assert "ignores provider overrides" in caplog.text


def test_the_requests_a_minute_of_the_settings_reach_the_provider() -> None:
    """`CF_PROVIDER_REQUESTS_PER_MINUTE` holds for this client as it does for the router."""
    fake = FakeOpenAI(lambda _: _Response("x"))

    def built(**overrides: object) -> int | None:
        address = "https://generativelanguage.googleapis.com/v1beta/openai/"
        llm = LLMClient(_settings(base_url=address, **overrides), client=fake)  # type: ignore[arg-type]
        return llm.provider._per_minute

    assert built() is None  # the provider then takes what its free tier takes
    assert built(provider_requests_per_minute={"gemini": 150}) == 150
    assert built(provider_requests_per_minute={"gemini": 0}) == 0
    assert built(provider_requests_per_minute={"groq": 7}) is None
