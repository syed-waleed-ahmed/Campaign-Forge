"""``/api/v2/learning`` and the suggestions for a brand (ADR-067)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.domain import Scope
from campaign_forge.domain.brand import MAX_TERMS, BrandProfile
from campaign_forge.domain.campaign import Campaign
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.brand_link import StoredBrands

from .test_campaigns import ME, _generate, _new, _platform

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


def _approve_without(platform: Platform, word: str | None) -> Campaign:
    """A new campaign, with its emails approved after a person took ``word`` out of them."""
    campaign_id = _new(platform)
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
    _approve_without(platform, None)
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


def test_a_word_is_suggested_banned_and_gone(
    platform: Platform, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _json(client.get(SUGGESTIONS), 404)
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain"))
    assert _json(client.get(SUGGESTIONS)) == {"edited": 0, "needed": 4, "suggestions": []}
    used_by = [_approve_without(platform, WORD) for _ in range(4)]

    def campaigns(self: StoredBrands, scope: Scope, brand_id: str) -> Mapping[str, Campaign]:
        return {campaign.id: campaign for campaign in used_by}

    monkeypatch.setattr(StoredBrands, "campaigns", campaigns)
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
    answered = _json(client.post(SUGGESTIONS, json=accept))
    assert answered["suggestions"] == []
    assert platform.memory.get_brand(ME, "EcoSip").banned_terms == [WORD]


def test_a_brand_without_room_refuses_with_the_reason(
    platform: Platform, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = [f"term {number}" for number in range(MAX_TERMS)]
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="plain", banned_terms=full))
    used_by = {c.id: c for c in (_approve_without(platform, WORD) for _ in range(4))}
    monkeypatch.setattr(StoredBrands, "campaigns", lambda *_: used_by)
    refused = _json(client.post(SUGGESTIONS, json={"term": WORD, "decision": "accept"}), 422)
    assert "which is the limit" in refused["error"]["details"][0]
