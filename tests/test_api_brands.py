"""``/api/v2``: brand profiles, and campaigns that follow one."""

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

KEY = {"X-API-Key": "key-alpha-0123456789"}
OTHER_KEY = {"X-API-Key": "key-beta-0123456789"}
BRIEF = {**json.loads(EXAMPLE_BRIEF.model_dump_json()), "channels": ["instagram", "email"]}
BRAND = {"name": "EcoSip", "voice": "Plain and warm.", "banned_terms": ["cheap"]}


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
            api_keys=f"{KEY['X-API-Key']},{OTHER_KEY['X-API-Key']}",
            api_rate_limit=1000,
        )
    )
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    app = create_app(platform.settings, platform=platform)
    with TestClient(app, headers=KEY) as test_client:
        yield test_client


def _brand(client: TestClient, **part: Any) -> dict[str, Any]:
    answer = client.post("/api/v2/brands", json={**BRAND, **part})
    assert answer.status_code == 201, answer.text
    return dict(answer.json())


def _campaign(client: TestClient, **body: Any) -> dict[str, Any]:
    values = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF, **body}
    answer = client.post("/api/v2/campaigns", json=values)
    assert answer.status_code == 201, answer.text
    return dict(answer.json())


def test_brands_over_http(client: TestClient) -> None:
    assert client.get("/api/v2/brands").json() == []
    created = client.post("/api/v2/brands", json=BRAND)
    brand = created.json()
    url = f"/api/v2/brands/{brand['id']}"
    assert (created.status_code, created.headers["location"]) == (201, url)
    assert (brand["profile"]["banned_terms"], brand["campaigns"]) == (["cheap"], 0)
    assert client.get(url).json() == brand
    assert client.get("/api/v2/brands").json() == [brand]

    profile = {**brand["profile"], "name": "Nordlys", "disclaimers": [{"text": "Hand wash."}]}
    changed = client.put(url, json={"base": brand["version"], "profile": profile})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["id"], changed.json()["profile"]["name"]) == (brand["id"], "Nordlys")
    assert changed.json()["version"] != brand["version"]
    stale = client.put(url, json={"base": brand["version"], "profile": BRAND})
    assert (stale.status_code, stale.json()["error"]["type"]) == (409, "conflict")
    assert client.post("/api/v2/brands", json={**BRAND, "name": "nordlys"}).status_code == 409
    assert client.get(url).json() == changed.json()

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == client.delete(url).status_code == 404


@pytest.mark.parametrize(
    "part",
    [
        {"name": ""},
        {"voice": "x" * 601},
        {"preferred_terms": ["Cheap"]},  # also banned
        {"disclaimers": [{"text": "Hand wash.", "required_in": ["billboard"]}]},
        {"colour": "red"},
    ],
)
def test_a_wrong_brand_is_refused(client: TestClient, part: dict[str, Any]) -> None:
    answer = client.post("/api/v2/brands", json={**BRAND, **part})
    assert (answer.status_code, answer.json()["error"]["type"]) == (422, "invalid_request")
    assert client.get("/api/v2/brands").json() == []


def test_a_campaign_with_a_brand_over_http(client: TestClient, platform: Platform) -> None:
    brand = _brand(client)
    types = {t["id"]: t["takes_brand"] for t in client.get("/api/v2/campaign-types").json()}
    assert types["email-sequence"] and not types["brand-kit"]
    campaign = _campaign(client, brand_id=brand["id"])
    url = f"/api/v2/campaigns/{campaign['id']}"
    assert campaign["brand"] == {"id": brand["id"], "name": "EcoSip"}
    assert client.post(f"{url}/generate", json={"revision": 1}).status_code == 202
    assert platform.runs.wait(30)

    # A field that is left out stays, and null takes the brand away.
    renamed = client.patch(url, json={"revision": 1, "name": "Autumn"}).json()
    assert renamed["brand"]["id"] == brand["id"]
    assert {c["outdated"] for c in renamed["content"]} == {False}
    without = client.patch(url, json={"revision": 2, "brand_id": None}).json()
    assert without["brand"] is None
    assert [c["outdated_by"] for c in without["content"]] == [["brand"]] * 2
    client.patch(url, json={"revision": 3, "brand_id": brand["id"]})
    unknown = client.patch(url, json={"revision": 4, "brand_id": "lost"})
    assert (unknown.status_code, unknown.json()["error"]["type"]) == (400, "bad_request")

    # The note stands at the words, in the text as it was saved.
    (email,) = (c for c in without["content"] if c["name"] == "email")
    text_url = f"{url}/content/{email['id']}"
    data = client.get(text_url).json()["data"]
    data["emails"][0]["preview_text"] = "Not cheap."
    edited = client.post(f"{text_url}/versions", json={"base_version": 1, "data": data}).json()
    assert edited["notes"] == [
        {
            "source": "brand",
            "path": "emails.0.preview_text",
            "quote": "cheap",
            "message": 'EcoSip never uses "cheap".',
            "can_accept": False,
        }
    ]

    assert client.get(f"/api/v2/brands/{brand['id']}").json()["campaigns"] == 1
    assert client.delete(f"/api/v2/brands/{brand['id']}").status_code == 204
    assert client.get(url).json()["brand"] == {"id": brand["id"], "name": None}
    refused = client.get(f"{url}/plan")
    assert (refused.status_code, refused.json()["error"]["type"]) == (409, "conflict")


def test_another_tenant_finds_no_brand(client: TestClient) -> None:
    brand = _brand(client)
    url = f"/api/v2/brands/{brand['id']}"
    assert client.get("/api/v2/brands", headers=OTHER_KEY).json() == []
    change = {"base": brand["version"], "profile": BRAND}
    for method, body in (("GET", None), ("PUT", change), ("DELETE", None)):
        answer = client.request(method, url, json=body, headers=OTHER_KEY)
        assert (answer.status_code, answer.json()["error"]["type"]) == (404, "not_found")
    values = {"name": "Theirs", "workflow": "email-sequence", "brand_id": brand["id"]}
    assert client.post("/api/v2/campaigns", json=values, headers=OTHER_KEY).status_code == 400
    # The same name is free for them, and the key alone does not mix the two.
    theirs = client.post("/api/v2/brands", json={**BRAND, "voice": "Loud."}, headers=OTHER_KEY)
    assert theirs.json()["id"] == brand["id"]
    assert client.get(url).json() == brand


def test_a_brand_check_over_http(client: TestClient, platform: Platform) -> None:
    brand = _brand(client, avoid=["Jokes"], disclaimers=[{"text": "Hand wash only."}])
    campaign = _campaign(client, brand_id=brand["id"])
    url = f"/api/v2/campaigns/{campaign['id']}/brand-check"
    empty = client.post(url)
    assert (empty.status_code, empty.json()["error"]["type"]) == (409, "conflict")
    client.post(f"/api/v2/campaigns/{campaign['id']}/generate", json={"revision": 1})
    assert platform.runs.wait(30)
    before = client.get(url).json()
    assert (before["can_check"], before["verdict"], before["expected_calls"]) == (True, None, 1)
    sentence, word = before["rules"]
    assert (sentence["kind"], sentence["status"]) == ("disclaimer", "broken")
    assert sentence["where"] == "every published text"
    assert [place["path"] for place in sentence["places"]] == ["emails.0", "emails.1", "emails.2"]
    assert {place["title"] for place in sentence["places"]} == {"Email sequence"}
    assert (word["rule"], word["status"], word["places"]) == ("cheap", "kept", [])

    assert client.post(url).status_code == 202
    assert platform.runs.wait(30)
    after = client.get(url).json()
    assert (after["running"], after["problem"]) == (False, None)
    assert after["verdict"]["simulated"] and after["verdict"]["voice"] is None
    assert [(rule["rule"], rule["kept"]) for rule in after["verdict"]["rules"]] == [("Jokes", None)]

    for method in ("GET", "POST"):
        assert client.request(method, url, headers=OTHER_KEY).status_code == 404
    assert client.delete(f"/api/v2/brands/{brand['id']}").status_code == 204
    gone = client.get(url).json()
    assert (gone["brand"], gone["rules"]) == ({"id": brand["id"], "name": None}, [])
    plain = _campaign(client)
    assert client.get(f"/api/v2/campaigns/{plain['id']}/brand-check").json()["brand"] is None


def test_a_brand_draft_over_http(client: TestClient, platform: Platform) -> None:
    started = client.post("/api/v2/brands/drafts", json={"url": "nordlys.test"})
    assert started.status_code == 202, started.text
    url = f"/api/v2/brands/drafts/{started.json()['id']}"
    assert platform.runs.wait(30)
    draft = client.get(url).json()
    assert (draft["running"], draft["simulated"], draft["problem"]) == (False, True, None)
    assert draft["profile"]["name"] == "nordlys.test"
    assert client.get("/api/v2/brands").json() == []  # a person saves it, or nobody
    assert client.post("/api/v2/brands", json=draft["profile"]).status_code == 201
    assert client.get(url, headers=OTHER_KEY).status_code == 404
    assert client.post("/api/v2/brands/drafts", json={"url": ""}).status_code == 422
