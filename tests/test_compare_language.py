"""``evals/compare_language.py`` with a scripted model: what it counts, prints and refuses."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from campaign_forge.config import isolated_settings
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.providers import CompletionRequest, FakeProvider

_SCRIPT = Path(__file__).resolve().parents[1] / "evals" / "compare_language.py"
_ITALIAN = (
    "La borraccia che tiene l'acqua fredda per 24 ore, anche quando il treno \u00e8 in ritardo. "
    "Resi gratuiti per 30 giorni. Solo per oggi la trovi nel nostro negozio."
)
_ENGLISH = "This is the bottle that keeps your water cold for the whole day, and you can repair it."


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("compare_language", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["compare_language"] = module  # its dataclasses look themselves up there
    spec.loader.exec_module(module)
    return module


def _model(request: CompletionRequest) -> str:
    """Italian emails for a brief that names the language, English ones for the other."""
    answer = json.loads(offline_responder(request))
    if "emails" in answer:
        prompt = "\n".join(message.content for message in request.messages)
        named = "in Italian, the way" in prompt
        for email in answer["emails"]:
            email["body"] = _ITALIAN if named else _ENGLISH
            email["subject"] = "Che cosa ti porti in treno?" if named else "What you take with you"
            email["preview_text"] = (
                "\u00c8 per te e per chi va in bici" if named else "It is for you"
            )
    return json.dumps(answer)


def _router(script: ModuleType) -> Any:
    router = script.live_router(isolated_settings(provider="fake", fallback_providers="groq"))
    router.add_provider("fake", FakeProvider(_model))
    return router


def test_without_live_nothing_is_sent(
    script: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "live_router", lambda _: pytest.fail("a router was built"))
    assert script.main([]) == 0
    assert "at most 40" in capsys.readouterr().out


def test_both_ways_are_compared_by_code(
    script: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    router = _router(script)
    monkeypatch.setattr(script, "live_router", lambda _: router)
    assert script.main(["--live"]) == 0
    printed = capsys.readouterr().out
    named, toned = printed.split("== written in the tone ==")[0:2]
    assert "email.emails.0.body" in named.split("key message word for word in:")[1]
    assert "'Solo per oggi' (scarcity)" in named  # the rules that the app does not use yet
    assert "read together: Italian" in named and "read together: English" in toned
    assert "fields in Italian: 0 of" in toned and "email.emails.0.body: English" in toned
    found = toned.split("key message word for word in: ")[1].splitlines()[0]
    assert found.startswith("copy.") and "email." not in found  # the offline copy has it
    assert _ITALIAN in toned and _ENGLISH in toned  # the emails of both ways, for a reader
    assert f"\n{router.sent} requests sent" in printed and router.sent <= script.MAX_REQUESTS


def test_the_ways_differ_only_in_how_they_ask_for_italian(script: ModuleType) -> None:
    named, toned = script.WAYS.values()
    assert named.model_copy(update={"language": None, "tone": toned.tone}) == toned


def test_no_request_after_the_last_one(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(script, "MAX_REQUESTS", 4)
    router = _router(script)
    outcomes = [script.write(way, router) for way in script.WAYS]
    assert router.sent == 4
    assert [outcome.status.split()[0] for outcome in outcomes] == ["paused", "paused"]
    assert "email" not in outcomes[1].texts
    assert "by nobody" in script.summary(outcomes[1])
