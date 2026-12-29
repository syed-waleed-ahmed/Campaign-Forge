"""``/api/v2/learning`` and the suggestions for a brand (ADR-067)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.domain.brand import MAX_TERMS, BrandProfile
from campaign_forge.domain.campaign import Campaign
from campaign_forge.services import LoginLinks, Platform

from .test_campaigns import BRIEF, ME, _generate, _platform

SUGGESTIONS = "/api/v2/brands/ecosip/suggestions"
#: A word that the demo writes in every email.
WORD = "quick"
#: Another tenant.
THEM = {"X-API-Key": "key-of-somebody-else"}


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(tmp_path, api_keys=THEM["X-API-Key"])
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> TestClient:
    links = LoginLinks()
    client = TestClient(create_app(platform.settings, platform=platform, links=links))
    client.headers["X-CF-Client"] = "web"
    link = {"X-CF-Login-Token": links.issue(ME)}
    assert client.post("/api/v2/session", headers=link).status_code == 200
    return client


def _json(answer: Any, status: int = 200) -> dict[str, Any]:
    assert answer.status_code == status, answer.text
    return dict(answer.json())


def _approve_without(
    platform: Platform, word: str | None, brand: str | None = "ecosip"
) -> Campaign:
    """A new campaign, with its emails approved after a person took ``word`` out of them."""
    campaign_id = platform.campaigns.create(
        ME, name="Summer", workflow="email-sequence", brief=BRIEF, brand_id=brand
    ).id
    view = _generate(platform, campaign_id)
    email = next(c for c in view.content if c.item.name == "email")
    version = 1
    if word is not None:
        data = {**email.version.artifact.data}
        data["emails"] = [
            {name: v.replace(f"{word} ", "") if isinstance(v, str) else v for name, v in e.items()}
            for e in data["emails"]
        ]
        platform.campaigns.edit(ME, campaign_id, email.item.id, base=1, data=data)
        version = 2
    platform.launch.approve(ME, campaign_id, email.item.id, version=version)
    return view.campaign


def test_the_counts_come_without_a_share_while_there_are_few(
    platform: Platform, client: TestClient
) -> None:
    assert _json(client.get("/api/v2/learning")) == {"needed": 10, "writing": [], "critic": []}
    _approve_without(platform, None, brand=None)
    report = _json(client.get("/api/v2/learning"))
    (row,) = report["writing"]
    assert (row["agent"], row["approved"], row["unchanged"]) == ("Email marketing", 1, 1)
    assert row["words"] == row["kept"] > 50
    assert row["share"] is None
    (critic,) = report["critic"]
    assert (critic["title"], critic["texts"], critic["often"]) == ("Email sequence", 1, None)
    assert critic["passed_kept"] + critic["failed_kept"] == 1
    # Nobody else sees it.
    assert _json(client.get("/api/v2/learning", headers=THEM))["writing"] == []


def test_a_word_is_suggested_banned_and_gone(platform: Platform, client: TestClient) -> None:
    _json(client.get(SUGGESTIONS), 404)
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain"))
    assert _json(client.get(SUGGESTIONS)) == {"edited": 0, "needed": 4, "suggestions": []}
    used_by = [_approve_without(platform, WORD) for _ in range(4)]
    view = _json(client.get(SUGGESTIONS))
    (found,) = view["suggestions"]
    assert view["edited"] == 4
    assert (found["term"], found["texts"], found["seen_in"], found["campaigns"]) == (WORD, 4, 4, 4)
    assert found["examples"][0]["campaign_id"] == used_by[-1].id
    assert (found["examples"][0]["version"], found["examples"][0]["approved_version"]) == (1, 2)

    # Another tenant has no such brand.
    accept = {"term": WORD, "decision": "accept"}
    _json(client.get(SUGGESTIONS, headers=THEM), 404)
    _json(client.post(SUGGESTIONS, json=accept, headers=THEM), 404)

    _json(client.post(SUGGESTIONS, json={"term": "bottle", "decision": "accept"}), 409)
    _json(client.post(SUGGESTIONS, json={"term": WORD, "decision": "maybe"}), 422)
    assert _outdated(platform, used_by[0]) == set()
    answered = _json(client.post(SUGGESTIONS, json=accept))
    assert answered["suggestions"] == []
    assert platform.memory.get_brand(ME, "EcoSip").banned_terms == [WORD]
    # The page says so before: every text that follows the brand, also the approved one.
    assert _outdated(platform, used_by[0]) == {("copy", False), ("email", True)}


def _outdated(platform: Platform, campaign: Campaign) -> set[tuple[str, bool]]:
    """The outdated texts of a campaign, and whether a person has approved them."""
    content = platform.campaigns.view(ME, campaign.id).content
    return {(c.item.name, c.approval is not None) for c in content if c.outdated}


def test_a_brand_without_room_refuses_with_the_reason(
    platform: Platform, client: TestClient
) -> None:
    full = [f"term {number}" for number in range(MAX_TERMS)]
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain", banned_terms=full))
    for _ in range(4):
        _approve_without(platform, WORD)
    refused = _json(client.post(SUGGESTIONS, json={"term": WORD, "decision": "accept"}), 422)
    assert "which is the limit" in refused["error"]["details"][0]


def _suggested(platform: Platform) -> None:
    """A brand for which :data:`WORD` is suggested."""
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain"))
    for _ in range(4):
        _approve_without(platform, WORD)


def _meanwhile(
    platform: Platform, monkeypatch: pytest.MonkeyPatch, somebody_else: Callable[[], object]
) -> None:
    """``somebody_else`` acts at the last moment before an answer is stored."""
    store = platform.learning._store
    answer = store.answer

    def later(*args: Any) -> None:
        somebody_else()
        answer(*args)

    monkeypatch.setattr(store, "answer", later)


def test_a_word_with_odd_characters_is_the_same_word_or_none(
    platform: Platform, client: TestClient
) -> None:
    _suggested(platform)
    half = '{"term": "\\ud83d", "decision": "accept"}'
    _json(client.post(SUGGESTIONS, content=half, headers={"Content-Type": "application/json"}), 422)
    for term in (
        "!!!",
        " ",
        "\0",
        "\u202e",
        "quick; DROP TABLE brands",
        "qu\u200bick",
        "%",
        "q_ick",
    ):
        refused = client.post(SUGGESTIONS, json={"term": term, "decision": "accept"})
        assert refused.status_code == 409, term
    for body in ({"term": ""}, {"term": "a" * 61}, {"term": [WORD]}, {}):
        _json(client.post(SUGGESTIONS, json={"decision": "reject", **body}), 422)
    assert platform.memory.get_brand(ME, "EcoSip").banned_terms == []
    # What is stored is the word as it was suggested, not what came with the request.
    _json(client.post(SUGGESTIONS, json={"term": f"\u202e{WORD.upper()}!", "decision": "accept"}))
    assert platform.memory.get_brand(ME, "EcoSip").banned_terms == [WORD]


def test_of_two_people_who_decide_at_once_the_one_who_bans_wins(
    platform: Platform, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _suggested(platform)
    _meanwhile(platform, monkeypatch, lambda: platform.brands.ban_term(ME, "ecosip", WORD))
    # Both ban it: once is enough. One rejects it: that did not count, and the answer says so.
    _json(client.post(SUGGESTIONS, json={"term": WORD, "decision": "accept"}))
    assert platform.memory.get_brand(ME, "EcoSip").banned_terms == [WORD]
    platform.brands.delete(ME, "ecosip")
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain"))
    refused = _json(client.post(SUGGESTIONS, json={"term": WORD, "decision": "reject"}), 409)
    assert "was banned by somebody else" in refused["error"]["message"]


def test_an_answer_for_a_brand_that_was_just_deleted_leaves_nothing(
    platform: Platform, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next brand with this name has the same key, and would never hear of the word."""
    _suggested(platform)
    with monkeypatch.context() as patch:
        _meanwhile(platform, patch, lambda: platform.brands.delete(ME, "ecosip"))
        _json(client.post(SUGGESTIONS, json={"term": WORD, "decision": "reject"}), 404)
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain"))
    assert [s["term"] for s in _json(client.get(SUGGESTIONS))["suggestions"]] == [WORD]
