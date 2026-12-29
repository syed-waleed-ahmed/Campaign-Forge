"""``/api/v2``: saved audiences, and campaigns that start from one."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.config import Settings
from campaign_forge.services import Platform

KEY = {"X-API-Key": "key-alpha-0123456789"}
OTHER_KEY = {"X-API-Key": "key-beta-0123456789"}
PROFILE = {
    "name": "Commuters",
    "description": "People who travel to work by train.",
    "criteria": ["25 to 45 years old"],
    "personas": [{"name": "Mara", "description": "Two hours on the train every day."}],
}
TEXT = (
    "People who travel to work by train.\nCriteria: 25 to 45 years old.\n"
    "Mara: Two hours on the train every day."
)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    platform = Platform(
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
            api_keys=f"{KEY['X-API-Key']},{OTHER_KEY['X-API-Key']}",
            api_rate_limit=1000,
        )
    )
    with TestClient(create_app(platform.settings, platform=platform), headers=KEY) as test_client:
        yield test_client
    platform.close()


def _audience(client: TestClient, **part: Any) -> dict[str, Any]:
    answer = client.post("/api/v2/audiences", json={"profile": {**PROFILE, **part}})
    assert answer.status_code == 201, answer.text
    return dict(answer.json())


def test_audiences_over_http(client: TestClient) -> None:
    assert client.get("/api/v2/audiences").json() == []
    created = client.post("/api/v2/audiences", json={"profile": PROFILE})
    audience = created.json()
    url = f"/api/v2/audiences/{audience['id']}"
    assert (created.status_code, created.headers["location"]) == (201, url)
    assert (audience["revision"], audience["campaigns"]) == (1, 0)
    assert audience["brief_text"] == TEXT
    assert audience["profile"]["personas"][0]["by"] == "person"
    assert client.get(url).json() == audience
    assert client.get("/api/v2/audiences").json() == [audience]

    profile = {**PROFILE, "name": "Train riders", "personas": []}
    changed = client.put(url, json={"revision": 1, "profile": profile})
    assert (changed.status_code, changed.json()["revision"]) == (200, 2)
    stale = client.put(url, json={"revision": 1, "profile": PROFILE})
    assert (stale.status_code, stale.json()["error"]["type"]) == (409, "conflict")
    taken = client.post("/api/v2/audiences", json={"profile": {**PROFILE, "name": "train RIDERS"}})
    assert taken.status_code == 409
    assert client.get(url).json() == changed.json()

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == client.delete(url).status_code == 404


@pytest.mark.parametrize(
    "part",
    [
        {"name": ""},
        {"description": "x" * 2001},
        {"description": "x" * 1990},  # too long together with the rest
        {"criteria": ["x"] * 11},
        {"personas": [{"name": "Mara", "description": "On the train.", "by": "model"}]},
        {"age": 40},
    ],
)
def test_a_wrong_audience_is_refused(client: TestClient, part: dict[str, Any]) -> None:
    answer = client.post("/api/v2/audiences", json={"profile": {**PROFILE, **part}})
    assert (answer.status_code, answer.json()["error"]["type"]) == (422, "invalid_request")
    assert client.get("/api/v2/audiences").json() == []


def test_a_campaign_that_starts_from_an_audience(client: TestClient) -> None:
    audience = _audience(client)
    use = {"id": audience["id"], "revision": 1}
    body = {
        "name": "Summer",
        "workflow": "email-sequence",
        "brief": {"target_audience": audience["brief_text"]},
        "audience": use,
    }
    campaign = client.post("/api/v2/campaigns", json=body).json()
    assert (campaign["audience"], campaign["brief"]["target_audience"]) == (use, TEXT)
    assert client.get(f"/api/v2/audiences/{audience['id']}").json()["campaigns"] == 1

    # A field that is left out stays, and null takes the audience away.
    url = f"/api/v2/campaigns/{campaign['id']}"
    assert client.patch(url, json={"revision": 1, "name": "Autumn"}).json()["audience"] == use
    without = client.patch(url, json={"revision": 2, "audience": None}).json()
    assert (without["audience"], without["brief"]["target_audience"]) == (None, TEXT)
    unknown = client.patch(url, json={"revision": 3, "audience": {"id": "lost", "revision": 1}})
    assert (unknown.status_code, unknown.json()["error"]["type"]) == (400, "bad_request")

    draft = client.get(f"{url}/audience-draft").json()
    assert draft == {"name": "Autumn", "description": TEXT, "criteria": [], "personas": []}
    values = {"profile": draft, "from_campaign": campaign["id"]}
    assert client.post("/api/v2/audiences", json=values).status_code == 201


def test_another_tenant_finds_no_audience(client: TestClient) -> None:
    audience = _audience(client)
    url = f"/api/v2/audiences/{audience['id']}"
    assert client.get("/api/v2/audiences", headers=OTHER_KEY).json() == []
    change = {"revision": 1, "profile": PROFILE}
    for method, body in (("GET", None), ("PUT", change), ("DELETE", None)):
        answer = client.request(method, url, json=body, headers=OTHER_KEY)
        assert (answer.status_code, answer.json()["error"]["type"]) == (404, "not_found")
    values = {"name": "Theirs", "audience": {"id": audience["id"], "revision": 1}}
    assert client.post("/api/v2/campaigns", json=values, headers=OTHER_KEY).status_code == 400
    mine = client.post("/api/v2/campaigns", json={**values, "name": "Mine"}).json()
    draft_url = f"/api/v2/campaigns/{mine['id']}/audience-draft"
    assert client.get(draft_url, headers=OTHER_KEY).status_code == 404
    stolen = {"profile": PROFILE, "from_campaign": mine["id"]}
    assert client.post("/api/v2/audiences", json=stolen, headers=OTHER_KEY).status_code == 404
    assert client.get(url).json()["profile"] == audience["profile"]
