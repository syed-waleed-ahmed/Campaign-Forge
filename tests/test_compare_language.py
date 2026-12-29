"""``evals/compare_language.py`` with a scripted model: what it counts, prints and waits for."""

from __future__ import annotations

import json
from collections.abc import Callable
from types import ModuleType
from typing import Any

import pytest

from campaign_forge.config import isolated_settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    ProviderAuthError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RateLimitedError,
)
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter

_ITALIAN = (
    "La borraccia che tiene l'acqua fredda per 24 ore, anche quando il treno \u00e8 in ritardo. "
    "Resi gratuiti per 30 giorni. Solo per oggi la trovi nel nostro negozio."
)
_ENGLISH = "This is the bottle that keeps your water cold for the whole day, and you can repair it."
_OTHER_ITALIAN = (
    "Puoi ripararla da solo, perch\u00e9 un tappo nuovo costa 4 euro.",
    "Se non ti piace, la rimandi indietro e non paghi niente.",
)
_OTHER_ENGLISH = (
    "A new lid costs 4 euros, and you put it on yourself.",
    "If you do not like it, you can send it back and pay nothing.",
)
Answer = Callable[[CompletionRequest], str]


@pytest.fixture
def script(scripts: Any) -> ModuleType:
    module: ModuleType = scripts("compare_language")
    return module


def _model(request: CompletionRequest) -> str:
    """Italian emails for a brief that names the language, English ones for the other."""
    answer = json.loads(offline_responder(request))
    if "emails" in answer:
        prompt = "\n".join(message.content for message in request.messages)
        named = "in Italian, the way" in prompt
        bodies = (_ITALIAN, *_OTHER_ITALIAN) if named else (_ENGLISH, *_OTHER_ENGLISH)
        for email, body in zip(answer["emails"], bodies, strict=True):
            email["body"] = body
            email["subject"] = "Che cosa ti porti in treno?" if named else "What you take with you"
            email["preview_text"] = (
                "\u00c8 per te e per chi va in bici" if named else "It is for you"
            )
            email["purpose"] = "This is the email that says what the bottle is for."
    return json.dumps(answer)


def _live(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, answer: Answer = _model, limit: int = 40
) -> list[float]:
    """Puts a scripted model behind the gate of the script. Returns the waits of the script."""
    waits: list[float] = []

    def router(settings: Any, provider: str, gate: Any, *, retries: int) -> ProviderRouter:
        assert (provider, retries) == ("gemini", 4)

        def respond(request: CompletionRequest) -> str:
            gate()
            return answer(request)

        return ProviderRouter(
            isolated_settings(provider="fake"), providers={"fake": FakeProvider(respond)}
        )

    gate, write = script.Gate, script.write
    monkeypatch.setattr(script, "live_router", router)
    monkeypatch.setattr(script, "Gate", lambda rate: gate(rate, limit, sleep=lambda _: None))
    monkeypatch.setattr(script, "write", lambda way, r: write(way, r, sleep=waits.append))
    return waits


def test_without_live_nothing_is_sent(
    script: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "live_router", lambda *_, **__: pytest.fail("a router was built"))
    assert script.main([]) == 0
    assert "at most 40" in capsys.readouterr().out


def test_both_ways_are_compared_by_code(
    script: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _live(script, monkeypatch) == []
    assert script.main(["--live"]) == 0
    printed = capsys.readouterr().out
    named, toned = printed.split("== written in the tone ==")[0:2]
    assert "email.emails.0.body" in named.split("key message word for word in:")[1]
    assert "'Solo per oggi' (scarcity)" in named  # the rules that the app does not use yet
    assert "read together: Italian" in named and "read together: English" in toned
    assert "fields in Italian: 0 of" in toned and "email.emails.0.body: English" in toned
    # What only the team reads is in English on purpose.
    assert "purpose" not in named and "in another language: none" in named
    found = toned.split("key message word for word in: ")[1].splitlines()[0]
    assert found.startswith("copy.") and "email." not in found  # the offline copy has it
    assert _ITALIAN in toned and _ENGLISH in toned  # the emails of both ways, for a reader
    assert "\n12 requests sent to gemini.\nCOMPLETE: both ways wrote all their texts.\n" in printed


def test_the_ways_differ_only_in_how_they_ask_for_italian(script: ModuleType) -> None:
    named, toned = script.WAYS.values()
    assert named.model_copy(update={"language": None, "tone": toned.tone}) == toned


def test_an_overloaded_provider_and_a_rate_limit_are_waited_out(
    script: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    errors: list[Exception] = [
        ProviderUnavailableError("503 high demand"),
        RateLimitedError("429 too many requests", retry_after=12.0),
    ]

    def busy(request: CompletionRequest) -> str:
        if errors:
            raise errors.pop(0)
        return _model(request)

    waits = _live(script, monkeypatch, busy)
    assert script.main(["--live"]) == 0
    assert waits == [60.0, 12.0]
    printed = capsys.readouterr().out
    assert "503 high demand. Going on in 60 seconds." in printed
    assert "429 too many requests. Going on in 12 seconds." in printed
    assert printed.splitlines()[-1].startswith("COMPLETE")


@pytest.mark.parametrize(
    ("error", "waits"),
    [
        (ProviderUnavailableError("503 high demand"), [60.0] * 5),
        (RateLimitedError("limit of the day", retry_after=3600.0), []),
        (QuotaExhaustedError("the quota is used"), []),
        (ProviderAuthError("the key is wrong"), []),
    ],
)
def test_a_run_that_cannot_go_on_says_why_in_its_last_line(
    script: ModuleType,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    waits: list[float],
) -> None:
    def broken(request: CompletionRequest) -> str:
        named = "in Italian, the way" in request.messages[-1].content
        if request.metadata["agent"] == "copywriter" and not named:
            raise error
        return _model(request)

    waited = _live(script, monkeypatch, broken)
    assert script.main(["--live"]) == 1
    assert waited == waits
    printed = capsys.readouterr().out
    assert "by nobody" in printed.split("== written in the tone ==")[1]
    last = printed.splitlines()[-1]
    assert last.startswith("NOT COMPLETE: written in the tone: step 'copy' ")
    assert str(error) in last


def test_no_request_after_the_last_one(
    script: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    waits = _live(script, monkeypatch, limit=5)
    assert script.main(["--live"]) == 1
    printed = capsys.readouterr().out
    assert waits == [] and "\n5 requests sent to gemini.\n" in printed
    assert "5 requests are used" in printed.splitlines()[-1]
