"""``evals/measure_writers.py``: the writers with and without the rule, without a real call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.library.common import product_rule
from campaign_forge.config import Settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter

INVENTED = {
    "invented": [
        {"text": "copy", "quote": "Made for", "reason": "Nobody said who it is made for."},
        {"text": "copy", "quote": "words that no text has", "reason": "-"},
        {"text": "poster", "quote": "Made for", "reason": "There is no such text."},
    ]
}


def _respond(request: CompletionRequest) -> str:
    if request.metadata["agent"] == "claims_judge":
        return json.dumps(INVENTED)
    if request.metadata["agent"] == "copywriter":
        copy = json.loads(offline_responder(request))
        return json.dumps({**copy, "body_copy": "**Made for** the way to work."})
    return offline_responder(request)


def _router(responder: Any = _respond, name: str = "gemini") -> tuple[ProviderRouter, FakeProvider]:
    fake = FakeProvider(responder, name=name)
    settings = Settings(_env_file=None, provider=name, gemini_api_key="k" * 24)  # type: ignore[call-arg]
    return ProviderRouter(settings, providers={name: fake}), fake


def _products(script: Any) -> list[dict[str, Any]]:
    return list(json.loads(script.BRIEFS.read_text(encoding="utf-8")))


def test_the_two_ways_differ_only_in_the_rule(scripts: Any) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    product = _products(script)[0]
    for way in script.WAYS:
        assert [t.writer for t in script.write(product, way, router)] == list(script.WRITERS)
    prompts = [request.messages[-1].content for request in fake.requests]
    assert all("leak on the laptop" in prompts[n] for n in (0, 3))  # what tempts a writer
    for name, one, other in zip(script.WRITERS, prompts[:4], prompts[4:], strict=True):
        core = name == "copy"
        rule = product_rule("the brief" if core else "the brief and the core copy")
        old = "Only claim what the brief supports."
        assert rule not in one and other.count(rule) == 1
        assert (old in one) is core and old not in other
        assert _plain(_plain(other).replace(rule, old if core else "")) == _plain(one)


def _plain(prompt: str) -> str:
    """Without the random marks around the framed data, and with single spaces."""
    return " ".join(word for word in prompt.split() if not word.endswith("]>>>"))


def test_only_quotes_that_are_in_the_text_count(scripts: Any) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    texts, problems = script.measure(_products(script)[:1], router)
    assert problems == [] and len(texts) == 8 and len(fake.requests) == 10
    assert [len(t.invented) for t in texts] == [1, 0, 0, 0, 1, 0, 0, 0]
    # Another model judges than the one that wrote.
    assert fake.requests[4].model != fake.requests[0].model
    table = script.summary(texts)
    assert 'bottle, copy, without the rule: "Made for"' in table
    assert "words that no text has" not in table


def test_a_failure_and_the_limit_are_reported(scripts: Any) -> None:
    script, live = scripts("measure_writers"), scripts("live")
    sent = {"n": 0}

    def respond(request: CompletionRequest) -> str:
        sent["n"] += 1
        if sent["n"] > 5:
            raise live.RequestLimitReached("40 requests are used")
        return "no json" if request.metadata["agent"] == "copywriter" else _respond(request)

    texts, problems = script.measure(_products(script), _router(respond)[0])
    assert texts == [] and problems[0].startswith("no texts for bottle, without the rule")
    assert problems[-1] == "stopped at jacket, without the rule: 40 requests are used"


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("measure_writers").main([]) == 0
    out = capsys.readouterr().out
    assert "30 calls and the repairs at gemini" in out and "at most 40 requests" in out
    assert "Nothing was sent" in out


def test_a_live_run_prints_the_result_and_writes_every_text(
    scripts: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = scripts("measure_writers")
    router, fake = _router()
    monkeypatch.setattr(script, "live_router", lambda settings, provider, gate: router)
    report = tmp_path / "writers.json"
    assert script.main(["--live", "--report", str(report)]) == 0
    assert len(fake.requests) == 30
    rows = json.loads(report.read_text(encoding="utf-8"))
    assert len(rows) == 24 and all(row["text"] for row in rows)
    assert "all       with      12      3                   3" in capsys.readouterr().out
