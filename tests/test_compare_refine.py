"""``evals/compare_refine.py``: changes, options and questions, without a real call."""

from __future__ import annotations

import json
import re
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
    # The offline demo always answers in English, and the first question is German.
    languages = re.findall(r"in the language of the question: (\w+) \((\w+)\)", printed)
    assert languages == [("NO", "English")] + [("yes", "English")] * (len(script.QUESTIONS) - 1)


@pytest.mark.parametrize("only", ["changes", "options", "questions"])
def test_one_group_can_be_asked_alone(
    script: Any,
    platform: Platform,
    answers: Limited,
    capsys: pytest.CaptureFixture[str],
    only: str,
) -> None:
    assert script.main(["--only", only]) == 0
    assert f"{script.GROUPS[only]} x {only}: {script.least(only)} calls" in capsys.readouterr().out
    assert script.compare(platform, only=only)
    assert answers.calls == script.least(only) < script.LEAST
    printed = capsys.readouterr().out
    asked = {"changes": "request met: ", "options": "  repeats: ", "questions": "\n  answer: "}
    assert {group: printed.count(line) for group, line in asked.items()} == {
        group: n if group == only else 0 for group, n in script.GROUPS.items()
    }


def test_options_that_repeat_a_line_are_named(script: Any) -> None:
    """The three that a real model gave: code dropped none of them then."""
    now = {
        "emails.0.subject": "Want to keep your water cold on the go?",
        "emails.1.subject": "Ice-cold water for 24 hours",
        "emails.1.body": "The body.",
        "emails.2.subject": "The 0.5-litre steel bottle for your commute",
    }
    older = {1: {**now, "emails.0.subject": "Keep your water cold on the go"}}
    given = [
        "Keep your water cold on the go",
        "The 0.5-litre steel bottle for your commute.",
        "ice-cold water for 24 hours",
        "A line of its own",
    ]
    assert script.repeats(given, "emails.0.subject", now, older) == [
        f"  1: {given[0]}",
        "     it was in version 1",
        f"  2: {given[1]}",
        "     the text has this at emails.2.subject",
        f"  3: {given[2]}",
        "     the text has this at emails.1.subject",
        f"  4: {given[3]}",
        "  repeats: 2 of 4 in the text already, 1 in an older version",
    ]
    # A whole email is a repeat by its body. Its own place is no other place.
    email = {"subject": "New", "body": "The body."}
    assert "  repeats: 0 of 1" in script.repeats([email], "emails.1", now, {})[-1]
    assert "  repeats: 1 of 1" in script.repeats([email], "emails.0", now, {})[-1]


def test_the_language_of_an_answer_is_told(script: Any) -> None:
    """The answers of a live run: the second one was in the language of the question before."""
    german, english, *more = (question for question, _ in script.QUESTIONS)
    assert script.language_of(german) == "German"
    assert {script.language_of(question) for question in (english, *more)} == {"English"}
    third = "Es gibt keine Ergebnisse, da der Nutzer noch keine importiert hat."
    assert script.manners(german, third) == (
        "in the language of the question: yes (German), "
        "writes about the user as somebody else: YES (der Nutzer)"
    )
    wrong = "Ich habe die \u00c4nderung vorgeschlagen, das Ziel zu pr\u00e4zisieren."
    assert script.manners(english, wrong) == (
        "in the language of the question: NO (German), writes about the user as somebody else: no"
    )
    assert script.language_of("200") == "unclear"


def test_a_text_is_shorter_when_a_fifth_of_it_is_gone(script: Any) -> None:
    """In a live run, every body had to be shorter, and one lost a single word."""
    *_, every = script.CASES
    before = {f"emails.{n}.body": "word " * 20 for n in range(3)}
    after = dict.fromkeys(before, "word " * 16)
    assert every.met(before, after)
    after["emails.0.body"] = "word " * 19
    assert not every.met(before, after)
    assert "  emails.0.body (20 words, now 19)" in script.difference(every, before, after)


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
