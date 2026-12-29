"""``/api/v2``: the assistant of a campaign."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.config import Settings
from campaign_forge.domain.assistant import MAX_QUESTION
from campaign_forge.services import Platform
from campaign_forge.ui.views import EXAMPLE_BRIEF

A = {"X-API-Key": "key-alpha-0123456789"}
BRIEF = {**json.loads(EXAMPLE_BRIEF.model_dump_json()), "channels": ["email"]}


def _platform(tmp_path: Path, **settings: Any) -> Platform:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": A["X-API-Key"],
        "api_rate_limit": 1000,
        **settings,
    }
    return Platform(Settings(_env_file=None, **values))  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(tmp_path)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as test_client:
        yield test_client


@pytest.fixture
def campaign(client: TestClient, platform: Platform) -> str:
    """The address of a campaign with texts."""
    body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
    created = client.post("/api/v2/campaigns", json=body, headers=A).json()
    url = f"/api/v2/campaigns/{created['id']}"
    client.post(f"{url}/generate", json={"revision": 1}, headers=A)
    assert platform.runs.wait(30)
    return url


def _ask(client: TestClient, platform: Platform, url: str, question: str, **more: Any) -> Any:
    """The last message with its answer."""
    body = {"question": question, **more}
    asked = client.post(f"{url}/assistant/messages", json=body, headers=A)
    assert asked.status_code == 202, asked.text
    assert platform.assistant.runs.wait(30)
    return client.get(f"{url}/assistant", headers=A).json()["turns"][-1]


def test_a_change_of_the_brief_over_http(
    client: TestClient, platform: Platform, campaign: str
) -> None:
    empty = client.get(f"{campaign}/assistant", headers=A).json()
    assert empty == {"turns": [], "older": 0, "expected_calls": 1}
    turn = _ask(client, platform, campaign, "Change the tone to calm")
    assert (turn["state"], turn["simulated"], turn["refused"]) == ("answered", True, [])
    (proposal,) = turn["proposals"]
    assert proposal["change"] == {
        "kind": "change_brief",
        "changes": [
            {
                "field": "tone",
                "old": BRIEF["tone"],
                "new": "calm",
                "old_text": BRIEF["tone"],
                "new_text": "calm",
            }
        ],
    }
    assert (proposal["state"], proposal["outdated"], proposal["expected_calls"]) == (
        "open",
        None,
        0,
    )
    apply = f"{campaign}/assistant/proposals/{proposal['id']}/apply"
    stale = client.post(apply, json={"revision": 9}, headers=A)
    assert (stale.status_code, stale.json()["error"]["type"]) == (409, "conflict")
    applied = client.post(apply, json={"revision": 1}, headers=A)
    assert applied.status_code == 200, applied.text
    assert applied.json()["brief"] == {**BRIEF, "tone": "calm"}
    assert all(content["outdated"] for content in applied.json()["content"])
    assert client.post(apply, json={"revision": 2}, headers=A).status_code == 409


def test_a_new_value_of_a_fact_over_http(
    client: TestClient, platform: Platform, campaign: str
) -> None:
    fact = {"label": "Price", "kind": "price", "value": "29 EUR", "source": "Price list"}
    added = client.post(f"{campaign}/facts", json=fact, headers=A).json()["facts"][0]
    turn = _ask(client, platform, campaign, "Change the price to 35 EUR")
    (proposal,) = turn["proposals"]
    assert proposal["change"] == {
        "kind": "change_fact",
        "fact_id": added["id"],
        "revision": 1,
        "label": "Price",
        "old": "29 EUR",
        "new": "35 EUR",
        "source": "Price list",
    }
    assert proposal["expected_calls"] == 0
    apply = f"{campaign}/assistant/proposals/{proposal['id']}/apply"
    assert client.post(apply, json={"revision": 1}, headers=A).status_code == 200
    (now,) = client.get(f"{campaign}/facts", headers=A).json()["facts"]
    assert (now["value"], now["former"], now["revision"]) == ("35 EUR", ["29 EUR"], 2)


def test_a_change_of_a_text_over_http(
    client: TestClient, platform: Platform, campaign: str
) -> None:
    content = client.get(campaign, headers=A).json()["content"]
    (email,) = (item for item in content if item["name"] == "email")
    turn = _ask(client, platform, campaign, "Make it shorter", about=email["id"])
    assert turn["about"] == email["id"]
    (proposal,) = turn["proposals"]
    assert proposal["change"] == {
        "kind": "refine_text",
        "content_id": email["id"],
        "title": "Email sequence",
        "version": 1,
        "part": "",
        "instruction": "Make it shorter",
    }
    assert proposal["expected_calls"] == 1
    url = f"{campaign}/assistant/proposals/{proposal['id']}"
    assert client.post(f"{url}/apply", json={"revision": 1}, headers=A).status_code == 200
    assert platform.runs.wait(30)
    now = client.get(campaign, headers=A).json()
    assert now["run"]["change"]["content_id"] == email["id"]

    turn = _ask(client, platform, campaign, "Write the emails again")
    (proposal,) = turn["proposals"]
    assert proposal["change"]["kind"] == "generate_text"
    assert proposal["expected_calls"] == proposal["change"]["expected_calls"] > 1
    url = f"{campaign}/assistant/proposals/{proposal['id']}"
    assert client.post(f"{url}/dismiss", headers=A).status_code == 204
    talk = client.get(f"{campaign}/assistant", headers=A).json()["turns"]
    states = [proposal["state"] for turn in talk for proposal in turn["proposals"]]
    assert states == ["applied", "dismissed"]
    assert client.delete(f"{campaign}/assistant", headers=A).status_code == 204
    assert client.get(f"{campaign}/assistant", headers=A).json()["turns"] == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": "   "},
        {"question": "x" * (MAX_QUESTION + 1)},
        {"question": "Hello?", "apply": True},
    ],
)
def test_a_question_has_words_and_a_limit(
    client: TestClient, campaign: str, body: dict[str, Any]
) -> None:
    assert client.post(f"{campaign}/assistant/messages", json=body, headers=A).status_code == 422
    assert client.get(f"{campaign}/assistant", headers=A).json()["turns"] == []


def test_a_question_about_a_text_of_no_campaign(client: TestClient, campaign: str) -> None:
    body = {"question": "Hello?", "about": "itm-unknown"}
    answer = client.post(f"{campaign}/assistant/messages", json=body, headers=A)
    assert answer.status_code == 404


def test_stop_and_retry_need_something_to_do(
    client: TestClient, platform: Platform, campaign: str
) -> None:
    for action in ("stop", "retry"):
        assert client.post(f"{campaign}/assistant/{action}", headers=A).status_code == 409


def test_questions_count_as_run_starts(tmp_path: Path) -> None:
    """They cost model calls, so the limit on starting runs holds for them too."""
    platform = _platform(tmp_path, api_run_limit=2)
    try:
        with TestClient(create_app(platform.settings, platform=platform)) as client:
            body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
            created = client.post("/api/v2/campaigns", json=body, headers=A).json()
            url = f"/api/v2/campaigns/{created['id']}"
            for _ in range(2):
                _ask(client, platform, url, "Hello?")
            refused = client.post(
                f"{url}/assistant/messages", json={"question": "Again?"}, headers=A
            )
            assert refused.status_code == 429
            assert len(client.get(f"{url}/assistant", headers=A).json()["turns"]) == 2
    finally:
        platform.close()
