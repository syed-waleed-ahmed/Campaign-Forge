"""``evals/compare_sources.py`` with the offline demo: what it sends, counts and prints."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

from campaign_forge.config import Settings, isolated_settings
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


def test_a_route_in_the_environment_sends_no_step_to_another_provider(
    script: ModuleType, scripts: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two providers in one comparison would not measure the same thing, and the pace is that
    of the one that was chosen. Of the environment, only its key counts."""
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        return httpx.Response(401, json={"error": {"message": "This key is none."}})

    live = scripts("live")
    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(
        script,
        "live_router",
        lambda *a, **options: live.live_router(*a, **options, transport=transport),
    )
    monkeypatch.setattr(script, "Gate", lambda pace: live.Gate(pace, sleep=lambda _: None))
    # What Settings() reads when the environment or the .env file has a route and a fallback.
    environment = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="groq",
        gemini_api_key="g" * 24,
        groq_api_key="q" * 24,
        fallback_providers="groq",
        agent_overrides={"audience_research": {"provider": "groq"}},
        free_only=False,
    )
    monkeypatch.setattr(script, "Settings", lambda: environment)
    assert script.main(["--live", "--provider", "gemini"]) == 1
    assert asked and set(asked) == {"generativelanguage.googleapis.com"}


def test_only_the_chosen_provider_and_its_key_count(script: ModuleType) -> None:
    environment = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="groq",
        gemini_api_key="g" * 24,
        groq_api_key="q" * 24,
        fallback_providers="groq",
        agent_overrides={"critic": {"provider": "openai"}},
        free_only=False,
    )
    chosen = script.settings_for(environment, "gemini")
    assert (chosen.provider, chosen.secret("gemini_api_key")) == ("gemini", "g" * 24)
    assert chosen.secret("groq_api_key") is None
    assert (chosen.fallback_providers, chosen.agent_overrides) == ("", {})
    assert chosen.free_only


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
    # A word is counted, which is not yet what the customer said: the reader is told first.
    assert printed.index(script.BY_WORDS) < printed.index("What only the customer said")


def test_the_saved_comparison_says_how_its_tables_count(script: ModuleType) -> None:
    """``docs/BENCHMARKS.md`` links this file, and its counts are words, not what was read."""
    saved = Path(__file__).parents[1] / "docs/benchmarks/2026-12-31-sources-gemini-live.txt"
    text = saved.read_text(encoding="utf-8")
    assert text.index(script.BY_WORDS) < text.index("What only the customer said")
