"""``evals/compare_refine.py``: changes, options and questions, without a real call."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import isolated_settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import RateLimitedError
from campaign_forge.orchestration import WorkflowEngine, default_registry
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter
from campaign_forge.services import Platform


@pytest.fixture
def script(scripts: Any) -> Any:
    return scripts("compare_refine")


class Limited:
    """The offline demo, with a rate limit at some of its calls and an end after others."""

    def __init__(self) -> None:
        self.calls = 0
        self.limited: tuple[int, ...] = ()
        self.last: tuple[int, type[BaseException]] | None = None

    def __call__(self, request: CompletionRequest) -> str:
        if self.last is not None and self.calls >= self.last[0]:
            raise self.last[1]("the requests are used")
        self.calls += 1
        if self.calls in self.limited:
            raise RateLimitedError("Too many requests.", retry_after=7)
        return offline_responder(request)


@pytest.fixture
def answers() -> Limited:
    return Limited()


@pytest.fixture
def platform(tmp_path: Path, answers: Limited) -> Iterator[Platform]:
    settings = isolated_settings(provider="fake", memory_db=tmp_path / "comparison.db")
    router = ProviderRouter(settings, providers={"fake": FakeProvider(answers)})
    engine = WorkflowEngine(default_registry(), router)
    platform = Platform(settings, engine=engine, background=False)
    yield platform
    platform.close()


def test_without_live_nothing_is_sent(script: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert script.main(["--provider", "groq"]) == 0
    printed = capsys.readouterr().out
    assert f"{script.LEAST} calls at groq when nothing is repaired" in printed
    assert "Nothing was sent" in printed


def test_everything_is_asked_with_the_calls_it_names(
    script: Any, platform: Platform, answers: Limited, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.compare(platform)
    assert answers.calls == script.LEAST < script.MAX_REQUESTS
    printed = capsys.readouterr().out
    assert printed.count("request met: ") == len(script.CASES)
    assert "it was before" not in printed, "a request must ask for something new"
    assert printed.count("dropped by code: ") == len(script.OPTIONS)
    assert printed.count("claim without support is gone: ") == 1
    assert '"kind":"change_brief"' in printed and '"kind":"refine_text"' in printed
    assert script.RESULTS in printed and "sales are unknown" in printed


def test_a_rate_limit_is_waited_for(
    script: Any, platform: Platform, answers: Limited, capsys: pytest.CaptureFixture[str]
) -> None:
    answers.limited = (2, script.LEAST + 1)  # a step of the first run, and the last question
    waits: list[float] = []
    assert script.compare(platform, waits.append)
    assert waits == [7, 7]
    assert "answer: " in capsys.readouterr().out


def test_what_there_is_at_the_request_limit_is_reported(
    script: Any,
    scripts: Any,
    platform: Platform,
    answers: Limited,
    capsys: pytest.CaptureFixture[str],
) -> None:
    left = len(script.QUESTIONS) + 1
    answers.last = (script.LEAST - left, scripts("live").RequestLimitReached)
    assert not script.compare(platform)
    assert answers.calls == script.LEAST - left
    printed = capsys.readouterr().out
    assert printed.count("request met: ") == len(script.CASES)
    assert printed.count("no result: ") == left and "the requests are used" in printed


def test_what_changed_elsewhere_is_counted(script: Any) -> None:
    case = script.CASES[0]
    before = {"emails.0.body": "One", "emails.1.body": "Two", "emails.2.body": "Three"}
    after = {**before, "emails.1.body": "A lid costs 4 euros.", "emails.2.body": "Other"}
    lines = script.difference(case, before, after)
    assert "  request met: yes" in lines
    assert "  other fields word for word the same: 1 of 2" in lines
    lines = script.difference(case, before, {"emails.0.body": "One"})
    assert "  request met: NO" in lines
    # What was true before the request says nothing about the answer to it.
    lines = script.difference(case, after, after)
    assert "  request met: it was before, so this says nothing" in lines


def test_a_claim_without_support_is_looked_for(script: Any) -> None:
    (case,) = (case for case in script.CASES if case.planted)
    before = {case.part: f"Cold for a whole day. {case.planted}"}
    for text, said in (("Cold all day.", "yes"), ("Dishwasher-safe.", "NO")):
        lines = script.difference(case, before, {case.part: text})
        assert f"  claim without support is gone: {said}" in lines
    assert case.gone in case.planted and case.gone not in json.dumps(script.BRIEF.model_dump())
