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


@pytest.mark.parametrize(
    ("what", "way", "sentences"),
    [
        ("emails", "before", 4),
        ("options", "before", 6),
        ("emails", "after", 2),
        ("options", "after", 3),
        ("emails", "reader", 1),
        ("options", "reader", 2),
    ],
)
def test_the_ways_differ_only_in_their_sentences(
    scripts: Any, what: str, way: str, sentences: int
) -> None:
    script = scripts("measure_repeats")
    router, fake = _router(script)
    asked = {}
    for name in ("fact", way):
        fake.requests.clear()
        script.write(_given(script), what, name, 1, router)
        asked[name] = fake.requests[0].messages
    assert asked["fact"][0] == asked[way][0]
    now, before = asked["fact"][1].content, asked[way][1].content
    taken = script.WAYS[way]
    assert sum(sentence in now for sentence in taken) == sentences
    for sentence, old in taken.items():
        assert sentence not in before
        now = now.replace(sentence, old)
    assert _plain(now) == _plain(before)
    assert ("use its preferred terms where they fit" in before) is (way == "before")
    # What the writer read in the campaign where it happened.
    assert "Hand wash only." in before and "Cold for 24 hours" in before


def test_the_first_answer_and_what_is_left_are_counted(scripts: Any) -> None:
    script = scripts("measure_repeats")
    router, fake = _router(script)
    given = _given(script)
    runs, problems = script.measure(given, router, 1, ("before", "after"))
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
    #                   texts same copy words facts alike means "every day" repairs texts same
    assert ["emails", "before", "3", "2", "3", "35", "5.0", "3", "0", "3", "1", "3", "0"] in lines
    assert ["emails", "after", "3", "0", "0", "22", "1.3", "0", "0", "0", "0", "3", "0"] in lines
    assert ["options", "before", "3", "1", "1", "23", "2.3", "2", "0", "1", "0", "2", "0"] in lines
    assert ["options", "after", "3", "0", "0", "19", "1.3", "0", "0", "0", "0", "3", "0"] in lines
    assert "options, after, it is light or small: 0 of 3" in script.summary(given, runs)
    light = "When it rains, that means no weight."
    run = script.Run("emails", "fact", 1, "m", (light, "When it snows.", ""), (light,), 0)
    shown = script.summary(given, [run])
    assert f'emails, fact, it is light or small: 1 of 1\n    "...{light}..."' in shown
    assert "begin with: When it rains, | When it snows. | " in shown
    row = next(line.split() for line in shown.splitlines() if line.startswith("emails  "))
    assert row[7:9] == ["2", "1"]


#: docs/BENCHMARKS.md: what each saved run counts, by what was written and in which way.
SAVED = {
    "": {
        "emails before": "9 6 9 32 5.0 9 0 9 3 9 4",
        "emails after": "9 1 6 25 3.4 2 0 6 1 9 0",
        "options before": "10 7 5 31 5.0 0 0 10 0 4 0",
        "options after": "15 5 5 19 3.1 2 0 6 1 7 0",
    },
    "-reader": {
        "emails after": "10 2 4 28 3.4 0 0 8 1 10 0",
        "emails reader": "9 0 0 45 2.7 9 5 3 0 9 0",
        "options after": "15 10 8 24 3.7 0 0 10 1 6 0",
        "options reader": "10 0 0 42 2.2 10 6 2 1 9 0",
    },
    "-fact": {
        "emails reader": "6 0 0 48 2.2 6 3 4 0 6 0",
        "emails fact": "9 0 0 38 1.9 0 0 2 0 9 0",
        "options reader": "15 0 0 35 2.1 15 0 8 0 9 0",
        "options fact": "15 0 0 30 2.0 2 0 2 0 9 0",
    },
}


@pytest.mark.parametrize("name", sorted(SAVED))
def test_the_saved_runs_have_the_numbers_of_the_benchmarks(
    scripts: Any, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    folder = Path(__file__).parents[1] / "docs/benchmarks"
    report = folder / f"2026-12-29-repeats{name}-gemini-live.json"
    assert scripts("measure_repeats").main(["--read", str(report)]) == 0
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    for row, numbers in SAVED[name].items():
        assert [*row.split(), *numbers.split()] in lines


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
    runs, problems = script.measure(_given(script), router, 3, ("reader", "fact"))
    assert runs == [] and problems[0].startswith("no emails, reader, round 1: ")
    assert problems[1:] == ["stopped at emails, fact, round 1: 24 requests are used"]


def test_without_live_nothing_is_sent(scripts: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert scripts("measure_repeats").main([]) == 0
    out = capsys.readouterr().out
    assert "reader and fact: 12 calls and the repairs at gemini" in out
    assert "at most 24 requests" in out and "Nothing was sent" in out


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
