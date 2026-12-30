"""``evals/compare_sources.py`` with the offline demo: what it sends, counts and prints."""

from __future__ import annotations

from types import ModuleType
from typing import Any

import pytest

from campaign_forge.config import isolated_settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.providers import FakeProvider, ProviderRouter


@pytest.fixture
def script(scripts: Any) -> ModuleType:
    module: ModuleType = scripts("compare_sources")
    return module


def test_without_live_nothing_is_sent(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main([]) == 0
    printed = capsys.readouterr().out
    planned = script.LEAST * script.ROUNDS * len(script.WAYS)
    assert f"{planned} calls when nothing is repaired" in printed and planned <= 30
    assert "Nothing was sent" in printed


def test_the_two_ways_differ_only_in_the_sources(script: ModuleType) -> None:
    fake = FakeProvider(offline_responder)
    router = ProviderRouter(isolated_settings(provider="fake"), providers={"fake": fake})
    without, given = (script.write(way, router) for way in script.WAYS)
    assert without.complete and given.complete
    assert without.calls == given.calls == script.LEAST
    assert (without.cited, given.cited) == (0, 2)  # the demo quotes the start of each source
    prompts = ["\n".join(m.content for m in request.messages) for request in fake.requests]
    assert ["kiosk on platform 4" in prompt for prompt in prompts] == [
        number == script.LEAST for number in range(2 * script.LEAST)
    ]


def test_every_word_that_is_counted_is_in_the_sources_and_not_in_the_brief(
    script: ModuleType,
) -> None:
    interview, page = (document.content for document in script.SOURCES.documents)
    brief = script.BRIEF.model_dump_json()
    for looked_for, text in ((script.POINTS, interview), (script.TRAPS, page)):
        for name, words in looked_for.items():
            found = script.Outcome("with", "", (), 0, 0, 0, {"email": {"body": text}})
            assert dict(script.places(found, words)), name
            known = script.Outcome("with", "", (), 0, 0, 0, {"email": {"body": brief}})
            assert not dict(script.places(known, words)), name


def test_the_table_tells_the_research_from_the_texts(script: ModuleType) -> None:
    def outcome(way: str, audience: str, email: str) -> Any:
        parts = {"audience": {"summary": audience}, "email": {"emails.0.body": email}}
        return script.Outcome(way, "completed", (), 5, 100, 1, parts)

    printed = script.summary(
        [
            outcome("without", "Trains.", "Cold water."),
            outcome("with", "They go to the kiosk.", "Skip the kiosk. It is leak-proof."),
            outcome("with", "They go to the kiosk.", "Cold water."),
        ]
    )
    lines = [" ".join(line.split()) for line in printed.splitlines()]
    assert "a bottle from the kiosk every morning 0 of 1, 0 of 1 2 of 2, 1 of 2" in lines
    assert "leak-proof 0 of 1, 0 of 1 0 of 2, 1 of 2" in lines
    assert 'with, run 1, email: "...Skip the kiosk. It is leak-proof...."' in lines
