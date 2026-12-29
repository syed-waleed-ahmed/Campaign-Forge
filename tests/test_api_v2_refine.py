"""``/api/v2``: a change of one text, options, and who may see them."""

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
from campaign_forge.services import Platform
from campaign_forge.ui.views import EXAMPLE_BRIEF

A = {"X-API-Key": "key-alpha-0123456789"}
B = {"X-API-Key": "key-beta-0123456789"}
BRIEF = {**json.loads(EXAMPLE_BRIEF.model_dump_json()), "channels": ["instagram", "email"]}


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
        api_keys=",".join([A["X-API-Key"], B["X-API-Key"]]),
        api_rate_limit=1000,
    )
    built = Platform(settings)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as test_client:
        yield test_client


@pytest.fixture
def email(client: TestClient, platform: Platform) -> str:
    """The address of the email sequence of a finished campaign."""
    body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=body, headers=A).json()
    url = f"/api/v2/campaigns/{campaign['id']}"
    client.post(f"{url}/generate", json={"revision": 1}, headers=A)
    assert platform.runs.wait(30)
    content = client.get(url, headers=A).json()["content"]
    (item,) = (c for c in content if c["name"] == "email")
    return f"{url}/content/{item['id']}"


def _ask(client: TestClient, url: str, **body: Any) -> Any:
    return client.post(url, json={"base_version": 1, **body}, headers=A)


def test_a_change_over_http(client: TestClient, platform: Platform, email: str) -> None:
    state = client.get(f"{email}/refine", headers=A).json()
    assert (state["refused"], state["whole_refused"], state["expected_calls"]) == (None, None, 1)
    assert "emails.1" in state["parts"] and "emails.1.subject" in state["parts"]
    assert (state["offers"], state["outcome"]) == ([], None)

    started = _ask(client, f"{email}/refine", part="emails.1", instruction="  Shorter  ")
    assert started.status_code == 202, started.text
    assert platform.runs.wait(30)
    campaign = client.get(email.rpartition("/content/")[0], headers=A).json()
    assert campaign["run"]["change"] == {
        "content_id": email.rpartition("/")[2],
        "part": "emails.1",
        "instruction": "Shorter",
        "options": None,
    }
    assert campaign["run"]["llm_calls"] == state["expected_calls"]
    content = client.get(email, headers=A).json()
    assert content["version"]["origin"] == "refined"
    assert content["version"]["note"] == "Shorter"
    assert client.get(f"{email}/refine", headers=A).json()["outcome"] == "version"


def test_options_over_http(client: TestClient, platform: Platform, email: str) -> None:
    started = _ask(client, f"{email}/options", part="emails.0.subject", count=2)
    assert started.status_code == 202, started.text
    assert platform.runs.wait(30)
    campaign = client.get(email.rpartition("/content/")[0], headers=A).json()
    assert campaign["run"]["change"]["options"] == 2
    (offer,) = client.get(f"{email}/refine", headers=A).json()["offers"]
    assert (offer["origin"], offer["part"], offer["simulated"]) == (
        "variation",
        "emails.0.subject",
        True,
    )
    assert len(offer["options"]) == 2 and offer["changes"] is None
    assert (offer["asked"], offer["dropped"]) == (2, {"same": 0, "limit": 0, "banned": 0})

    url = f"{email}/options/{offer['id']}"
    picked = _ask(client, f"{url}/pick", option=1)
    assert picked.status_code == 201, picked.text
    assert picked.json()["data"]["emails"][0]["subject"] == offer["options"][1]
    assert picked.json()["version"]["origin"] == "variation"
    again = _ask(client, f"{url}/pick", option=1)
    assert (again.status_code, again.json()["error"]["type"]) == (409, "conflict")
    assert client.post(f"{url}/dismiss", headers=A).status_code == 409


def test_options_can_be_dropped(client: TestClient, platform: Platform, email: str) -> None:
    _ask(client, f"{email}/options", part="name")
    assert platform.runs.wait(30)
    (offer,) = client.get(f"{email}/refine", headers=A).json()["offers"]
    assert client.post(f"{email}/options/{offer['id']}/dismiss", headers=A).status_code == 204
    assert client.get(f"{email}/refine", headers=A).json()["offers"] == []
    assert client.get(email, headers=A).json()["newest_version"] == 1


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("refine", {"instruction": ""}, 422),
        ("refine", {"instruction": "   "}, 422),
        ("refine", {"instruction": "x" * 501}, 422),
        ("refine", {}, 422),
        ("refine", {"instruction": "x", "part": "../../etc"}, 422),
        ("refine", {"instruction": "x", "part": "emails.99"}, 404),
        ("refine", {"instruction": "x", "agent": "copywriter"}, 422),
        ("options", {"part": ""}, 422),
        ("options", {"part": "name", "count": 1}, 422),
        ("options", {"part": "name", "count": 6}, 422),
    ],
)
def test_a_bad_request_starts_nothing(
    client: TestClient, email: str, path: str, body: dict[str, Any], status: int
) -> None:
    answer = _ask(client, f"{email}/{path}", **body)
    assert answer.status_code == status, answer.text
    campaign = client.get(email.rpartition("/content/")[0], headers=A).json()
    assert campaign["run"]["change"] is None


def test_another_tenant_finds_none_of_it(
    client: TestClient, platform: Platform, email: str
) -> None:
    _ask(client, f"{email}/options", part="name")
    assert platform.runs.wait(30)
    (offer,) = client.get(f"{email}/refine", headers=A).json()["offers"]
    body = {"base_version": 1}
    for method, url, json_body in (
        ("GET", f"{email}/refine", None),
        ("POST", f"{email}/refine", {**body, "instruction": "x"}),
        ("POST", f"{email}/options", {**body, "part": "name"}),
        ("POST", f"{email}/options/{offer['id']}/pick", {**body, "option": 0}),
        ("POST", f"{email}/options/{offer['id']}/dismiss", None),
    ):
        answer = client.request(method, url, json=json_body, headers=B)
        assert answer.status_code == 404, f"{method} {url}"
    assert len(client.get(f"{email}/refine", headers=A).json()["offers"]) == 1
