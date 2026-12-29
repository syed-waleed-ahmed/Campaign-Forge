"""``evals/measure_structured.py``: the same agents with and without a schema, without a call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.orchestration import default_registry
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter

from .sdk_http import http as httpx


def _router(responder: Any) -> ProviderRouter:
    settings = Settings(_env_file=None, provider="fake")  # type: ignore[call-arg]
    return ProviderRouter(settings, providers={"fake": FakeProvider(responder)})


def test_every_measured_agent_has_what_it_needs(scripts: Any) -> None:
    script = scripts("measure_structured")
    artifacts = script.upstream()
    for agent in script.AGENTS:
        required = {i.kind for i in default_registry().spec(agent).inputs if i.required}
        assert required <= set(artifacts)
    routers = {way: _router(offline_responder) for way in script.WAYS}
    results, stopped = script.measure(routers, script.AGENTS)
    assert len(results) == 32 and not stopped
    assert all(r.ok and r.answers == 1 and r.repairs == 0 for r in results)


def test_repairs_failures_and_the_limit_are_reported(scripts: Any) -> None:
    script, live = scripts("measure_structured"), scripts("live")

    def second_answer_is_good(request: CompletionRequest) -> str:
        return "not json" if len(request.messages) == 2 else offline_responder(request)

    calls = {"n": 0}

    def never_good(request: CompletionRequest) -> str:
        calls["n"] += 1
        if calls["n"] > 2:
            raise live.RequestLimitReached("40 requests are used")
        return "not json"

    routers = {"json": _router(never_good), "schema": _router(second_answer_is_good)}
    results, stopped = script.measure(routers, ("ad_copy",))
    assert [(r.way, r.ok, r.repairs, r.answers) for r in results] == [
        ("json", False, 1, 2),
        ("schema", True, 1, 2),
    ]
    assert stopped == "stopped in round 2 at ad_copy, json: 40 requests are used"
    table = script.summary(results)
    assert table.count("ad_copy") == 2 and "all" in table


def test_a_live_run_sends_the_schema_one_way_only(
    scripts: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The whole script against a local transport: what would go to the provider."""
    script, live = scripts("measure_structured"), scripts("live")
    formats: list[str] = []

    def answer(request: Any) -> Any:
        sent = json.loads(request.content)
        formats.append(sent["response_format"]["type"])
        asked = CompletionRequest.from_prompts(*(m["content"] for m in sent["messages"]))
        text = offline_responder(asked.model_copy(update={"metadata": {"agent": "ad_copy"}}))
        message = {"role": "assistant", "content": text}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
        head = {"id": "1", "object": "chat.completion", "created": 1, "model": sent["model"]}
        return httpx.Response(200, json={**head, "choices": [choice], "usage": usage})

    def router(settings: Settings, provider: str, gate: Any) -> ProviderRouter:
        transport = httpx.MockTransport(answer)
        built: ProviderRouter = live.live_router(settings, provider, gate, transport=transport)
        return built

    settings = Settings(_env_file=None, gemini_api_key="k" * 24)  # type: ignore[call-arg]
    monkeypatch.setattr(script, "Settings", lambda: settings)
    monkeypatch.setattr(script, "Gate", lambda per_minute: live.Gate(1e6))
    monkeypatch.setattr(script, "live_router", router)
    monkeypatch.setattr(script, "AGENTS", ("ad_copy",))
    report = tmp_path / "structured.json"
    assert script.main(["--live", "--report", str(report)]) == 0
    assert formats == ["json_object", "json_schema"] * 2
    out = capsys.readouterr().out
    assert "4 requests sent" in out and "2 of 2" in out
    assert [r["enforced"] for r in json.loads(report.read_text(encoding="utf-8"))] == [0, 1, 0, 1]


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("measure_structured").main([]) == 0
    out = capsys.readouterr().out
    assert "32 calls and the repairs at gemini" in out and "Nothing was sent" in out
