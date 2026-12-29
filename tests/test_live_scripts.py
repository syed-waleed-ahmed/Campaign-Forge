"""``evals/live.py``: real calls of the measuring scripts are counted, paced and limited."""

from __future__ import annotations

import json
from types import ModuleType
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.providers import CompletionRequest

from .sdk_http import http as httpx


def _settings(**values: Any) -> Settings:
    keys = {"groq_api_key": "k" * 24, "gemini_api_key": "k" * 24}
    return Settings(_env_file=None, **{**keys, **values})  # type: ignore[call-arg]


def _answer(request: Any) -> Any:
    message = {"role": "assistant", "content": '{"ok": true}'}
    body = {
        "id": "1",
        "object": "chat.completion",
        "created": 1,
        "model": json.loads(request.content)["model"],
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
    }
    return httpx.Response(200, json=body)


def test_the_gate_keeps_the_pace_and_stops_at_the_limit(scripts: Any) -> None:
    live: ModuleType = scripts("live")
    waits: list[float] = []
    gate = live.Gate(12, 3, sleep=waits.append, clock=lambda: 100.0)
    for _ in range(3):
        gate()
    assert waits == [5.0, 10.0]  # the clock of the test stands still
    with pytest.raises(live.RequestLimitReached):
        gate()
    assert gate.sent == 3
    assert max(live.PER_MINUTE.values()) <= 15 and live.MAX_REQUESTS <= 40


def test_retries_count_and_the_limit_is_not_retried(scripts: Any) -> None:
    live = scripts("live")
    answers = iter([httpx.Response(503, headers={"retry-after": "0"})])
    transport = httpx.MockTransport(lambda request: next(answers, None) or _answer(request))
    gate = live.Gate(1e6, 2)
    settings = _settings(fallback_providers="groq")
    router = live.live_router(settings, "gemini", gate, transport=transport)
    request = CompletionRequest.from_prompts("s", "u", max_tokens=50)
    assert router.complete("critic", request).text == '{"ok": true}'
    assert gate.sent == 2  # the overloaded answer and the good one
    with pytest.raises(live.RequestLimitReached):
        router.complete("critic", request)


def test_a_missing_key_is_named(scripts: Any) -> None:
    live = scripts("live")
    router = live.live_router(_settings(groq_api_key=None), "groq", live.Gate(60))
    with pytest.raises(SystemExit, match="GROQ_API_KEY"):
        router.complete("critic", CompletionRequest.from_prompts("s", "u"))
