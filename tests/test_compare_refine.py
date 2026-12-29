"""``evals/compare_refine.py``: changes, options and questions, without a real call."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from campaign_forge.config import isolated_settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import RateLimitedError
from campaign_forge.orchestration import WorkflowEngine, default_registry
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.providers.fake import FakeProvider
from campaign_forge.services import Platform

_SCRIPT = Path(__file__).resolve().parents[1] / "evals" / "compare_refine.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("compare_refine", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["compare_refine"] = module  # its dataclasses look themselves up there
    spec.loader.exec_module(module)
    return module


class Limited:
    """The offline demo, with a rate limit at some of its calls."""

    def __init__(self, *limited: int) -> None:
        self.calls, self.limited = 0, limited

    def __call__(self, request: CompletionRequest) -> str:
        self.calls += 1
        if self.calls in self.limited:
            raise RateLimitedError("Too many requests.", retry_after=7)
        return offline_responder(request)


@pytest.fixture
def answers() -> Limited:
    return Limited()


@pytest.fixture
def platform(script: ModuleType, tmp_path: Path, answers: Limited) -> Iterator[Platform]:
    settings = isolated_settings(provider="fake", memory_db=tmp_path / "comparison.db")
    router = script.CountedRouter(settings)
    router.add_provider("fake", FakeProvider(answers))
    engine = WorkflowEngine(default_registry(), router)
    platform = Platform(settings, engine=engine, background=False)
    yield platform
    platform.close()


def test_without_live_nothing_is_sent(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main([]) == 0
    printed = capsys.readouterr().out
    assert f"{script.LEAST} calls when nothing is repaired" in printed
    assert "Nothing was sent" in printed


def test_everything_is_asked_with_the_calls_it_names(
    script: ModuleType, platform: Platform, answers: Limited, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.compare(platform)
    assert answers.calls == script.LEAST < script.MAX_REQUESTS
    printed = capsys.readouterr().out
    assert printed.count("request met: ") == len(script.CASES)
    assert printed.count("dropped by code: ") == len(script.OPTIONS)
    assert '"kind":"change_brief"' in printed and '"kind":"refine_text"' in printed


def test_a_rate_limit_is_waited_for(
    script: ModuleType, platform: Platform, answers: Limited, capsys: pytest.CaptureFixture[str]
) -> None:
    answers.limited = (2, script.LEAST + 1)  # a step of the first run, and the last question
    waits: list[float] = []
    assert script.compare(platform, waits.append)
    assert waits == [7, 7]
    assert "answered: " in capsys.readouterr().out


def test_no_request_is_sent_after_the_last_allowed_one(
    script: ModuleType,
    platform: Platform,
    answers: Limited,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(script, "MAX_REQUESTS", script.LEAST - len(script.QUESTIONS) - 1)
    assert not script.compare(platform)
    assert answers.calls == script.MAX_REQUESTS
    assert "no result: The run is paused" in capsys.readouterr().out


def test_what_changed_elsewhere_is_counted(script: ModuleType) -> None:
    case = script.CASES[0]
    before = {"emails.0.body": "One", "emails.1.body": "Two", "emails.2.body": "Three"}
    after = {**before, "emails.1.body": "Two. 2-year warranty.", "emails.2.body": "Other"}
    lines = script.difference(case, before, after)
    assert "  request met: yes" in lines
    assert "  other fields word for word the same: 1 of 2" in lines
    lines = script.difference(case, before, {"emails.0.body": "One"})
    assert "  request met: NO" in lines
