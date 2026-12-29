"""``/api/v2``: the campaign table, copies, the archive, deletion and what needs a person."""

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


def _create(client: TestClient, name: str, **body: Any) -> str:
    values = {"name": name, "workflow": "email-sequence", "brief": BRIEF, **body}
    answer = client.post("/api/v2/campaigns", json=values)
    assert answer.status_code == 201, answer.text
    return str(answer.json()["id"])


def _generate(client: TestClient, platform: Platform, campaign_id: str) -> None:
    url = f"/api/v2/campaigns/{campaign_id}"
    revision = client.get(url).json()["revision"]
    assert client.post(f"{url}/generate", json={"revision": revision}).status_code == 202
    assert platform.runs.wait(30)


def _table(client: TestClient, **params: Any) -> list[str]:
    answer = client.get("/api/v2/campaigns", params=params)
    assert answer.status_code == 200, answer.text
    return [c["name"] for c in answer.json()["campaigns"]]


def test_the_table_over_http(client: TestClient) -> None:
    lamp = {**BRIEF, "product_name": "Nordlys lamp"}
    _create(client, "Spring", brief=lamp)
    _create(client, "Autumn", workflow="ad-pack")
    _create(client, "Winter")
    assert _table(client) == ["Winter", "Autumn", "Spring"]
    assert _table(client, sort="name") == ["Autumn", "Spring", "Winter"]
    assert _table(client, search="nordlys") == ["Spring"]
    assert _table(client, workflow="ad-pack") == ["Autumn"]
    assert _table(client, status="planned") == []
    assert _table(client, archived=True) == []
    (row,) = client.get("/api/v2/campaigns", params={"search": "lamp"}).json()["campaigns"]
    assert (row["product"], row["archived_at"], row["status"]) == ("Nordlys lamp", None, "draft")
    for wrong in ({"status": "lost"}, {"sort": "size"}, {"search": "x" * 201}):
        assert client.get("/api/v2/campaigns", params=wrong).status_code == 422


def test_a_cursor_fits_only_its_own_order(client: TestClient) -> None:
    # U+FDFA is one character, and eighteen when it is folded for sorting.
    names = ["\ufdfa" * 100 + str(number) for number in range(3)]
    for name in names:
        _create(client, name)
    params = {"sort": "name", "limit": 1}
    cursor = client.get("/api/v2/campaigns", params=params).json()["next"]
    assert _table(client, **params, cursor=cursor) == [names[1]]
    answer = client.get("/api/v2/campaigns", params={"cursor": cursor})
    assert (answer.status_code, answer.json()["error"]["type"]) == (422, "invalid_request")


def test_copy_archive_and_delete_over_http(client: TestClient, platform: Platform) -> None:
    source = _create(client, "Summer")
    url = f"/api/v2/campaigns/{source}"
    _generate(client, platform, source)
    copied = client.post(f"{url}/duplicate", json={"name": "Autumn", "texts": True})
    assert copied.status_code == 201
    copy = copied.json()
    assert copied.headers["location"] == f"/api/v2/campaigns/{copy['id']}"
    assert (copy["name"], copy["status"], copy["run"]) == ("Autumn", "draft", None)
    assert {(c["version"], c["origin"]) for c in copy["content"]} == {(1, "copied")}
    bare = client.post(f"{url}/duplicate", json={}).json()
    assert (bare["name"], bare["content"]) == ("Summer (copy)", [])

    assert client.post(f"{url}/archive").json()["archived_at"] is not None
    assert "Summer" not in _table(client) and _table(client, archived=True) == ["Summer"]
    assert client.post(f"{url}/unarchive").json()["archived_at"] is None

    extent = {"texts": 2, "versions": 2, "runs": 1, "imports": 0, "messages": 0}
    assert client.get(f"{url}/extent").json() == extent
    run_id = client.get(url).json()["run"]["id"]
    assert client.get(f"/api/v1/executions/{run_id}").status_code == 200
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == client.delete(url).status_code == 404
    assert sorted(_table(client)) == ["Autumn", "Summer (copy)"]
    # The other version of the API reads the same records.
    assert client.get(f"/api/v1/executions/{run_id}").status_code == 404


def test_what_needs_a_person_over_http(client: TestClient, platform: Platform) -> None:
    campaign_id = _create(client, "Summer")
    assert client.get("/api/v2/attention").json() == []
    _generate(client, platform, campaign_id)
    changed = {"revision": 1, "brief": {**BRIEF, "goal": "Sell more"}}
    assert client.patch(f"/api/v2/campaigns/{campaign_id}", json=changed).status_code == 200
    (entry,) = client.get("/api/v2/attention").json()
    assert (entry["campaign_id"], entry["reason"]) == (campaign_id, "outdated")
    assert (entry["outdated"], entry["detail"]) == (2, None)
    assert client.get("/api/v2/attention", headers=OTHER_KEY).json() == []
