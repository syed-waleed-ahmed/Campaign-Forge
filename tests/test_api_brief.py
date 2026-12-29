"""The optional fields of a brief over HTTP: what a form can offer, and what a text shows."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.config import isolated_settings
from campaign_forge.models import CampaignBrief
from campaign_forge.services import Platform

from .agent_helpers import BRIEF

KEY = {"X-API-Key": "key-alpha-0123456789"}
OTHER = {"X-API-Key": "key-beta-0123456789"}


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = isolated_settings(
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
        api_keys="key-alpha-0123456789,key-beta-0123456789",
        api_rate_limit=1000,
    )
    built = Platform(settings, background=False)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as test_client:
        yield test_client


def _get(client: TestClient, address: str) -> Any:
    answer = client.get(address, headers=KEY)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _email(client: TestClient, **options: Any) -> tuple[str, dict[str, Any]]:
    """The address and the email text of a generated campaign with these brief options."""
    brief = {**BRIEF.model_dump(mode="json"), **options}
    body = {"name": "Summer", "workflow": "email-sequence", "brief": brief}
    created = client.post("/api/v2/campaigns", json=body, headers=KEY)
    assert created.status_code == 201, created.text
    url = f"/api/v2/campaigns/{created.json()['id']}"
    assert client.post(f"{url}/generate", json={"revision": 1}, headers=KEY).status_code == 202
    campaign = client.get(url, headers=KEY).json()
    (item,) = (c for c in campaign["content"] if c["name"] == "email")
    address = f"{url}/content/{item['id']}"
    return address, client.get(address, headers=KEY).json()


def test_a_form_gets_everything_that_a_brief_can_name(client: TestClient) -> None:
    assert client.get("/api/v2/brief-options").status_code == 401
    options = client.get("/api/v2/brief-options", headers=KEY).json()
    assert [o["id"] for o in options["objectives"]] == [
        "awareness",
        "traffic",
        "leads",
        "sales",
        "loyalty",
    ]
    assert "EUR" in options["currencies"]
    states = {language["tag"]: language["word_rules"] for language in options["languages"]}
    assert states["en"] == "on" and states["it"] in ("on", "off") and states["de"] == "none"
    # What is offered is accepted.
    for language in options["languages"]:
        for currency in options["currencies"][:1]:
            CampaignBrief.model_validate(
                {
                    **BRIEF.model_dump(),
                    "language": language["tag"],
                    "budget": {"amount": 1, "currency": currency},
                }
            )


def test_a_type_names_the_options_it_uses(client: TestClient) -> None:
    types = {t["id"]: t["brief_options"] for t in _get(client, "/api/v2/campaign-types")}
    texts = ["key_messages", "exclusions", "language"]
    assert types["full-campaign"] == ["objective", "budget", "duration_weeks", *texts]
    assert types["email-sequence"] == ["objective", "duration_weeks", *texts]
    assert types["ad-pack"] == ["objective", *texts]


def test_a_text_without_options_is_read_by_the_english_rules(client: TestClient) -> None:
    _, text = _email(client)
    assert text["language"] is None and text["key_messages"] == []
    assert text["word_rules"] == {"language": "en", "name": "English", "state": "on", "message": ""}


def test_a_text_shows_what_code_could_and_could_not_check(client: TestClient) -> None:
    address, text = _email(
        client,
        language="de",
        key_messages=["Free returns for 30 days"],
        exclusions=["Billig"],
    )
    assert text["language"] == "de"
    assert text["word_rules"]["state"] == "none" and "German" in text["word_rules"]["message"]
    assert [m["text"] for m in text["key_messages"]] == ["Free returns for 30 days"]

    data = text["data"]
    data["emails"][0]["body"] = "Nicht billig, aber gut. Free returns for 30 days."
    edit = {"base_version": text["newest_version"], "data": data}
    edited = client.post(f"{address}/versions", json=edit, headers=KEY)
    assert edited.status_code == 201, edited.text
    assert [(n["source"], n["quote"]) for n in edited.json()["notes"]] == [("exclusion", "billig")]
    assert edited.json()["key_messages"][0]["places"] == ["emails.0.body"]
    # A draft gets the same answer while someone writes, and nothing is saved.
    data["emails"][0]["body"] = "This is our billig bottle, and it is made for you. Order it today."
    draft = client.post(f"{address}/check", json={"data": data}, headers=KEY).json()
    assert [(n["source"], n["quote"]) for n in draft["notes"]] == [
        ("language", "This is our billig bottle, and it is"),
        ("exclusion", "billig"),
    ]
    assert draft["key_messages"] == [{"text": "Free returns for 30 days", "places": []}]
    assert client.get(address, headers=KEY).json()["newest_version"] == 2
    # The edit is still in the language that the brief asked for.
    assert edited.json()["language"] == "de"
    assert client.get(address, headers=OTHER).status_code == 404
