"""``evals/measure_repeats.py``: the prompts before and after, without a real call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.library.content import own_point
from campaign_forge.config import Settings
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter

OPTIONS = [
    "It keeps water cold for 24 hours, so the drink you pour at breakfast is still cold tonight.",
    "The bottle holds 0.5 litres. That is a small bottle that fits next to a laptop in a bag.",
    "One price, 29 EUR, and a warranty of two years. After that, you have paid 4 cents a day.",
]


def _given(script: Any) -> dict[str, Any]:
    return dict(json.loads(script.BRIEF.read_text(encoding="utf-8")))


def _router(script: Any) -> tuple[ProviderRouter, FakeProvider]:
    """A model that repeats itself, unless it is told not to."""
    emails = _given(script)["emails"]
    same = emails["emails"][0]["body"]

    def respond(request: CompletionRequest) -> str:
        asked = request.messages[1].content
        repaired = len(request.messages) > 2
        if request.metadata["agent"] == "option_writer":
            told = own_point("option") in asked
            return json.dumps({"options": OPTIONS if told else [same, *OPTIONS[:2]]})
        told = own_point("email") in asked or repaired
        bodies = OPTIONS if told else [same] * 3
        written = [
            {**e, "body": f"{b} Hand wash only."}
            for e, b in zip(emails["emails"], bodies, strict=True)
        ]
        return json.dumps({**emails, "emails": written})

    fake = FakeProvider(respond, name="gemini")
    settings = Settings(_env_file=None, provider="gemini", gemini_api_key="k" * 24)  # type: ignore[call-arg]
    return ProviderRouter(settings, providers={"gemini": fake}), fake


def _plain(prompt: str) -> str:
    """Without the random marks around the framed data, and with single spaces."""
    return " ".join(word for word in prompt.split() if not word.endswith("]>>>"))


def test_the_two_ways_differ_only_in_the_sentences(scripts: Any) -> None:
    script = scripts("measure_repeats")
    router, fake = _router(script)
    for what, sentences in (("emails", 2), ("options", 3)):
        fake.requests.clear()
        for way in ("after", "before"):
            script.write(_given(script), what, way, 1, router)
        after, before = (
            next(r for r in fake.requests if (new in r.messages[1].content) is told)
            for told in (True, False)
            for new in [own_point("email")]
        )
        text = after.messages[1].content
        assert sum(sentence in text for sentence in script.SENTENCES) == sentences
        for sentence, old in script.SENTENCES.items():
            assert sentence not in before.messages[1].content
            text = text.replace(sentence, old)
        assert _plain(text) == _plain(before.messages[1].content)
        assert after.messages[0] == before.messages[0]
        assert "use its preferred terms where they fit" in before.messages[1].content
        # What the writer read in the campaign where it happened.
        assert "Hand wash only." in text and "Cold for 24 hours" in text


def test_the_first_answer_and_what_is_left_are_counted(scripts: Any) -> None:
    script = scripts("measure_repeats")
    router, fake = _router(script)
    given = _given(script)
    runs, problems = script.measure(given, router, 1)
    assert problems == [] and len(fake.requests) == 5  # one repair, of the emails before
    assert [(r.what, r.way, r.repairs) for r in runs] == [
        ("emails", "before", 1),
        ("emails", "after", 0),
        ("options", "before", 0),
        ("options", "after", 0),
    ]
    assert len(set(runs[0].first)) == 1 and len(set(runs[0].kept)) == 3
    assert (len(runs[2].first), len(runs[2].kept)) == (3, 2)  # code dropped the old text
    lines = [line.split() for line in script.summary(given, runs).splitlines()]
    #                   texts same copy facts "every day" repairs texts same
    assert ["emails", "before", "3", "2", "3", "5.0", "3", "1", "3", "0"] in lines
    assert ["emails", "after", "3", "0", "0", "1.3", "0", "0", "3", "0"] in lines
    assert ["options", "before", "3", "1", "1", "2.3", "1", "0", "2", "0"] in lines
    assert ["options", "after", "3", "0", "0", "1.3", "0", "0", "3", "0"] in lines


def test_an_answer_without_texts_counts_none(scripts: Any) -> None:
    script = scripts("measure_repeats")
    assert script._read("no json") == () and script._read('{"emails": "none"}') == ()
    assert script._read('{"emails": [{"body": "a"}, {"subject": "b"}]}') == ("a",)
    nothing = script.Run("emails", "after", 1, "m", (), (), 0)
    assert "after   0      0" in script.summary(_given(script), [nothing])


def test_a_failure_and_the_limit_are_reported(scripts: Any) -> None:
    script, live = scripts("measure_repeats"), scripts("live")
    left = iter(["no json"] * 2)

    def respond(request: CompletionRequest) -> str:
        if (answer := next(left, None)) is None:
            raise live.RequestLimitReached("24 requests are used")
        return answer

    fake = FakeProvider(respond, name="gemini")
    settings = Settings(_env_file=None, provider="gemini", gemini_api_key="k" * 24)  # type: ignore[call-arg]
    router = ProviderRouter(settings, providers={"gemini": fake})
    runs, problems = script.measure(_given(script), router, 3)
    assert runs == [] and problems[0].startswith("no emails, before, round 1: ")
    assert problems[1:] == ["stopped at emails, after, round 1: 24 requests are used"]


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("measure_repeats").main([]) == 0
    out = capsys.readouterr().out
    assert "12 calls and the repairs at gemini" in out and "at most 24 requests" in out
    assert "Nothing was sent" in out


def test_a_live_run_writes_every_text_and_can_be_read_again(
    scripts: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = scripts("measure_repeats")
    router, _ = _router(script)
    monkeypatch.setattr(script, "live_router", lambda settings, provider, gate: router)
    report = tmp_path / "repeats.json"
    assert script.main(["--live", "--rounds", "2", "--report", str(report)]) == 0
    printed = capsys.readouterr().out
    assert len(json.loads(report.read_text(encoding="utf-8"))) == 8
    assert script.main(["--read", str(report)]) == 0
    assert capsys.readouterr().out.strip() in printed
