"""``/api/v2``: plans that take over earlier runs."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.services import Platform

from .test_api_v2 import BRIEF, A, _client, _create, _email_url, _error, _generated, _settings


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with _client(platform) as test_client:
        yield test_client


def _plan(client: TestClient, url: str, **params: Any) -> dict[str, Any]:
    answer = client.get(f"{url}/plan", params=params, headers=A)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def _generate(client: TestClient, platform: Platform, url: str, **body: Any) -> dict[str, Any]:
    revision = client.get(url, headers=A).json()["revision"]
    answer = client.post(f"{url}/generate", json={"revision": revision, **body}, headers=A)
    assert answer.status_code == 202, answer.text
    assert platform.runs.wait(30)
    return dict(client.get(url, headers=A).json())


def test_a_plan_says_what_is_taken_over_and_the_run_does_it(
    client: TestClient, platform: Platform
) -> None:
    campaign = _create(client, workflow="full-campaign")
    url = f"/api/v2/campaigns/{campaign['id']}"
    plan = _plan(client, url)
    assert not plan["up_to_date"] and plan["expected_calls"] == plan["all_calls"]
    assert all(step["taken_from"] is None and not step["edited"] for step in plan["steps"])
    first = _generate(client, platform, url)["run"]
    assert all(step["taken_from"] is None for step in first["steps"])

    brief = {**BRIEF, "channels": ["linkedin", "email"]}
    client.patch(url, json={"revision": 1, "brief": brief}, headers=A)
    plan = _plan(client, url)
    assert 0 < plan["expected_calls"] < plan["all_calls"]
    reference = {"id": first["id"], "started_at": first["started_at"]}
    taken = {step["id"]: step["taken_from"] for step in plan["steps"] if step["taken_from"]}
    assert taken == dict.fromkeys(("audience", "market", "positioning", "copy", "email"), reference)
    changes = {text["name"]: text["change"] for text in plan["deliverables"]}
    assert (changes["copy"], changes["social"]) == ("kept", "written")

    run = _generate(client, platform, url, expected_calls=plan["expected_calls"])["run"]
    assert run["llm_calls"] == plan["expected_calls"]
    assert {s["id"]: s["taken_from"] for s in run["steps"] if s["taken_from"]} == taken


def test_one_text_or_everything_again(client: TestClient, platform: Platform) -> None:
    campaign = _generated(client, platform)
    url = f"/api/v2/campaigns/{campaign['id']}"
    plan = _plan(client, url)
    assert plan["up_to_date"] and plan["expected_calls"] == 0
    body = {"revision": 1}
    message = _error(client.post(f"{url}/generate", json=body, headers=A), 409, "conflict")
    assert "nothing to write" in message["message"]

    # The email sequence and its review. The copy it is made from is taken over.
    assert _plan(client, url, only="email")["expected_calls"] == 2
    view = _generate(client, platform, url, only="email", expected_calls=2)
    assert view["run"]["llm_calls"] == 2
    assert {c["name"]: c["version"] for c in view["content"]} == {"email": 2, "copy": 1}

    plan = _plan(client, url, fresh=True)
    assert plan["expected_calls"] == plan["all_calls"] > 1
    view = _generate(client, platform, url, fresh=True)
    assert {c["name"]: c["version"] for c in view["content"]} == {"email": 3, "copy": 2}


def test_requests_for_a_plan_that_cannot_be(client: TestClient, platform: Platform) -> None:
    campaign = _generated(client, platform)
    url = f"/api/v2/campaigns/{campaign['id']}"
    plan = f"{url}/plan"
    _error(client.get(plan, params={"only": "poem"}, headers=A), 404, "not_found")
    both = {"only": "email", "fresh": True}
    _error(client.get(plan, params=both, headers=A), 400, "bad_request")
    _error(client.get(plan, params={"only": "x" * 101}, headers=A), 422, "invalid_request")
    generate = f"{url}/generate"
    _error(client.post(generate, json={"revision": 1, **both}, headers=A), 400, "bad_request")
    wrong = {"revision": 1, "only": "email", "expected_calls": 5}
    message = _error(client.post(generate, json=wrong, headers=A), 409, "conflict")["message"]
    assert "calls now: 2, before: 5" in message
    assert client.get(url, headers=A).json() == campaign  # nothing started


def test_an_edited_text_is_marked_in_the_plan(client: TestClient, platform: Platform) -> None:
    campaign = _generated(client, platform)
    data = client.get(_email_url(campaign), headers=A).json()["data"]
    data["name"] = "My own name"
    edit = {"base_version": 1, "data": data}
    client.post(f"{_email_url(campaign)}/versions", json=edit, headers=A)
    url = f"/api/v2/campaigns/{campaign['id']}"
    plan = _plan(client, url)
    assert [step["id"] for step in plan["steps"] if step["edited"]] == ["email"]
    edited = {text["name"]: text["edited"] for text in _plan(client, url)["deliverables"]}
    assert edited == {"email": True, "copy": False}
