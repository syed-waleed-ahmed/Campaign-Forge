"""``/api/v2``: campaigns over HTTP, browser sessions, and the web app's files."""

from __future__ import annotations

import json
import re
import threading
import urllib.request
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

import uvicorn
from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api import web as web_module
from campaign_forge.api.__main__ import serve_local
from campaign_forge.api.gate import scope_for
from campaign_forge.api.permissions import ENDPOINTS, OPEN
from campaign_forge.cli import main as cli_main
from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.exceptions import StorageError
from campaign_forge.services import LoginLinks, Platform, SessionService
from campaign_forge.ui.views import EXAMPLE_BRIEF
from tests.member_helpers import as_member, join, quick

ALPHA = "key-alpha-0123456789"
BETA = "key-beta-0123456789"
A = {"X-API-Key": ALPHA}
B = {"X-API-Key": BETA}
#: What the web app sends with every change.
WEB = {"X-CF-Client": "web"}
BRIEF = {**json.loads(EXAMPLE_BRIEF.model_dump_json()), "channels": ["instagram", "email"]}

FACT = {"label": "Price", "kind": "price", "value": "29 EUR"}
SOURCE = {"title": "Survey", "text": "40 of 60 people drink coffee on the way to work."}


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": f"{ALPHA},{BETA}",
        "api_rate_limit": 1000,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    # Google Analytics is set up without its key file: whoever gets as far as asking it is told
    # so with 400, and nobody is asked.
    google = {"ga4_property_id": "1", "ga4_key_file": "no-such-key.json"}
    built = Platform(_settings(tmp_path, **google, api_run_limit=100))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with _client(platform) as test_client:
        yield test_client


def _client(platform: Platform, **options: Any) -> TestClient:
    base_url = options.pop("base_url", "http://testserver")
    app = create_app(platform.settings, platform=platform, **options)
    return TestClient(app, base_url=base_url)


def _cookie(token: str) -> dict[str, str]:
    return {"Cookie": f"cf_session={token}"}


def _error(response: Any, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error: dict[str, Any] = response.json()["error"]
    assert error["type"] == kind
    return error


def _create(client: TestClient, **body: Any) -> dict[str, Any]:
    values = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF, **body}
    answer = client.post("/api/v2/campaigns", json=values, headers=A)
    assert answer.status_code == 201, answer.text
    return dict(answer.json())


def _generated(client: TestClient, platform: Platform) -> dict[str, Any]:
    campaign = _create(client)
    url = f"/api/v2/campaigns/{campaign['id']}"
    answer = client.post(f"{url}/generate", json={"revision": 1}, headers=A)
    assert answer.status_code == 202, answer.text
    assert platform.runs.wait(30)
    return dict(client.get(url, headers=A).json())


def _email_url(campaign: dict[str, Any]) -> str:
    (email,) = (c for c in campaign["content"] if c["name"] == "email")
    return f"/api/v2/campaigns/{campaign['id']}/content/{email['id']}"


# --------------------------------------------------------------------------- #
# Campaigns
# --------------------------------------------------------------------------- #
def test_the_whole_path_over_http(client: TestClient, platform: Platform) -> None:
    draft = _create(client, brief={"product_name": "EcoSip"})
    url = f"/api/v2/campaigns/{draft['id']}"
    assert (draft["status"], draft["revision"], draft["run"]) == ("draft", 1, None)
    assert "goal" in draft["missing"]
    error = _error(client.get(f"{url}/plan", headers=A), 422, "incomplete_brief")
    assert "goal: missing" in error["details"]

    saved = client.patch(url, json={"revision": 1, "brief": BRIEF}, headers=A).json()
    assert (saved["revision"], saved["missing"], saved["name"]) == (2, [], "Summer")
    plan = client.get(f"{url}/plan", headers=A).json()
    assert plan["revision"] == 2 and plan["simulated"] and plan["data_use_notice"] is None
    assert [d["title"] for d in plan["deliverables"]] == ["Email sequence", "Core copy"]
    assert 0 < plan["expected_calls"] < plan["max_calls"]

    started = client.post(f"{url}/generate", json={"revision": 2}, headers=A)
    assert started.status_code == 202 and started.json()["run"]["status"] in (
        "starting",
        "running",
        "completed",
    )
    assert platform.runs.wait(30)
    campaign = client.get(url, headers=A).json()
    assert (campaign["status"], campaign["run"]["status"]) == ("planned", "completed")
    assert campaign["run"]["llm_calls"] == plan["expected_calls"]
    steps = [(step["id"], step["name"]) for step in campaign["run"]["steps"]]
    assert steps == [(step["id"], step["name"]) for step in plan["steps"]]
    assert campaign["run"]["simulated"] and all(c["simulated"] for c in campaign["content"])

    content = client.get(_email_url(campaign), headers=A).json()
    subject = content["limits"]["fields"]["emails[].subject"]
    assert (subject["max"], subject["recommended"]) == (150, 60)
    assert "<h3>Email 1" in content["html"] and content["version"]["model"] == "fake-model"
    data = content["data"]
    data["emails"][0]["subject"] = "A subject of my own"
    edited = client.post(
        f"{_email_url(campaign)}/versions",
        json={"base_version": 1, "data": data, "note": "Shorter"},
        headers=A,
    )
    assert edited.status_code == 201, edited.text
    version = edited.json()["version"]
    assert (version["number"], version["origin"], version["note"]) == (2, "edited", "Shorter")
    assert version["model"] is None

    compared = client.get(
        f"{_email_url(campaign)}/compare", params={"old": 1, "new": 2}, headers=A
    ).json()
    (change,) = compared["changes"]
    assert change["path"] == "emails.0.subject"
    assert {s["op"] for s in change["segments"]} >= {"added", "removed"}

    restored = client.post(
        f"{_email_url(campaign)}/versions/1/restore", json={"base_version": 2}, headers=A
    ).json()
    assert restored["version"]["restored_from"] == 1
    versions = client.get(f"{_email_url(campaign)}/versions", headers=A).json()
    assert [v["number"] for v in versions] == [3, 2, 1]
    old = client.get(_email_url(campaign), params={"version": 2}, headers=A).json()
    assert (old["version"]["number"], old["newest_version"]) == (2, 3)

    for form, kind in (
        ("md", "text/markdown"),
        ("html", "text/html"),
        ("json", "application/json"),
    ):
        file = client.get(f"{url}/export", params={"format": form}, headers=A)
        assert file.headers["content-type"].startswith(kind)
        assert file.headers["content-disposition"] == f'attachment; filename="summer.{form}"'
        assert file.headers["x-content-type-options"] == "nosniff"
        assert "SIMULATED" in file.text or '"simulated": true' in file.text


def test_a_stale_change_gets_409_and_saves_nothing(client: TestClient, platform: Platform) -> None:
    campaign = _generated(client, platform)
    url = f"/api/v2/campaigns/{campaign['id']}"
    assert client.patch(url, json={"revision": 1, "name": "B"}, headers=A).status_code == 200
    _error(client.patch(url, json={"revision": 1, "name": "C"}, headers=A), 409, "conflict")
    _error(client.post(f"{url}/generate", json={"revision": 1}, headers=A), 409, "conflict")
    assert client.get(url, headers=A).json()["name"] == "B"

    content = client.get(_email_url(campaign), headers=A).json()
    content["data"]["name"] = "Theirs"
    edit = {"base_version": 1, "data": content["data"]}
    versions = f"{_email_url(campaign)}/versions"
    assert client.post(versions, json=edit, headers=A).status_code == 201
    message = _error(client.post(versions, json=edit, headers=A), 409, "conflict")["message"]
    assert "Version 2" in message
    _error(
        client.post(f"{versions}/1/restore", json={"base_version": 1}, headers=A), 409, "conflict"
    )


def test_an_invalid_edit_names_every_problem(client: TestClient, platform: Platform) -> None:
    campaign = _generated(client, platform)
    data = client.get(_email_url(campaign), headers=A).json()["data"]
    data["emails"][0]["subject"] = "x" * 151
    data["emails"][1]["body"] = ""
    answer = client.post(
        f"{_email_url(campaign)}/versions", json={"base_version": 1, "data": data}, headers=A
    )
    details = _error(answer, 422, "invalid_edit")["details"]
    assert [d.split(":")[0] for d in details] == ["emails.0.subject", "emails.1.body"]


def test_a_draft_is_checked_without_saving_it(client: TestClient, platform: Platform) -> None:
    url = _email_url(_generated(client, platform))
    content = client.get(url, headers=A).json()
    data = content["data"]
    data["emails"][0]["subject"] = "x" * 151
    data["emails"][1]["body"] = "Guaranteed."
    answer = client.post(f"{url}/check", json={"data": data}, headers=A)
    assert answer.status_code == 200, answer.text
    checked = answer.json()
    assert [(n["path"], n["quote"]) for n in checked["notes"]] == [("emails.1.body", "Guaranteed")]
    assert [p["path"] for p in checked["problems"]] == ["emails.0.subject"]
    assert len(client.get(f"{url}/versions", headers=A).json()) == 1
    _error(client.post(f"{url}/check", json={"data": "text"}, headers=A), 422, "invalid_request")


def test_wrong_requests_are_refused(client: TestClient) -> None:
    def create(**body: Any) -> Any:
        return client.post("/api/v2/campaigns", json={"name": "A", **body}, headers=A)

    _error(create(workflow="competitor-report"), 400, "bad_request")
    _error(create(name=" "), 422, "invalid_request")
    _error(create(brief={"goal": "x" * 501}), 422, "invalid_request")
    _error(create(budget=100), 422, "invalid_request")
    url = f"/api/v2/campaigns/{_create(client)['id']}"
    _error(client.patch(url, json={"name": "No revision"}, headers=A), 422, "invalid_request")
    skip = {"revision": 1, "skip_steps": ["copy"]}
    _error(client.patch(url, json=skip, headers=A), 400, "bad_request")
    _error(client.get(f"{url}/export", headers=A), 409, "conflict")
    _error(client.get(f"{url}/export", params={"format": "pdf"}, headers=A), 422, "invalid_request")
    _error(client.post(f"{url}/resume", headers=A), 404, "not_found")
    _error(client.get("/api/v2/campaigns/cmp-000000000000", headers=A), 404, "not_found")


def test_pages_of_campaigns(client: TestClient) -> None:
    created = {_create(client, name=f"Campaign {n}")["id"] for n in range(5)}
    seen: list[str] = []
    params: dict[str, Any] = {"limit": 2}
    while True:
        page = client.get("/api/v2/campaigns", params=params, headers=A).json()
        seen += [c["id"] for c in page["campaigns"]]
        if page["next"] is None:
            break
        params["cursor"] = page["next"]
    assert len(seen) == 5 and set(seen) == created
    for cursor in ("nonsense", "e30=", "WzEsMiwzXQ=="):
        answer = client.get("/api/v2/campaigns", params={"cursor": cursor}, headers=A)
        _error(answer, 422, "invalid_request")


def test_run_starts_count_for_both_versions_of_the_api(tmp_path: Path) -> None:
    platform = Platform(_settings(tmp_path, api_run_limit=1))
    try:
        with _client(platform) as client:
            _generated(client, platform)
            body = {"brief": BRIEF, "workflow": "ad-pack"}
            _error(client.post("/api/v1/campaigns", json=body, headers=A), 429, "rate_limited")
    finally:
        platform.close()


def test_a_database_that_fails_is_reported(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> Any:
        raise StorageError("The campaign database cannot be used: disk full.")

    monkeypatch.setattr(platform.campaigns, "page", broken)
    _error(client.get("/api/v2/campaigns", headers=A), 500, "storage_error")
    monkeypatch.setattr(platform.sessions, "find", broken)
    _error(client.get("/api/v2/campaigns", headers=_cookie("x")), 500, "storage_error")


# --------------------------------------------------------------------------- #
# Who may do what
# --------------------------------------------------------------------------- #
def _operations(client: TestClient) -> list[tuple[str, str]]:
    schema = client.get("/openapi.json").json()
    return [
        (method.upper(), path)
        for path, methods in schema["paths"].items()
        if path.startswith("/api/v2/")
        for method in methods
    ]


class _Ids(dict[str, str]):
    """Values for the places in a path. One that has no value here gets a number."""

    def __missing__(self, name: str) -> str:
        return "1"


def test_every_endpoint_needs_credentials(client: TestClient) -> None:
    operations = _operations(client)
    assert len(operations) >= 18
    for method, path in operations:
        if ENDPOINTS[f"{method} {path}"] is OPEN:
            continue
        url = re.sub(r"\{\w+\}", "1", path)
        _error(client.request(method, url, headers=WEB), 401, "unauthorized")


def test_another_tenant_finds_nothing(client: TestClient, platform: Platform) -> None:
    campaign = _generated(client, platform)
    email = _email_url(campaign).rsplit("/", 1)[1]
    days = {"first_day": "2026-01-01", "last_day": "2026-01-31"}
    bodies: dict[str, dict[str, Any]] = {
        "PATCH /api/v2/campaigns/{campaign_id}": {"revision": 1, "name": "Mine"},
        "POST /api/v2/campaigns/{campaign_id}/generate": {"revision": 1},
        "POST /api/v2/campaigns/{campaign_id}/duplicate": {"texts": True},
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/check": {"data": {}},
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/versions": {
            "base_version": 1,
            "data": {},
        },
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/deliveries": {"version": 1},
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/buffer": {
            "version": 1,
            "channel_id": "li",
        },
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/brevo": {
            "version": 1,
            "sender_id": 7,
        },
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/versions/{number}/restore": {
            "base_version": 1
        },
        "PUT /api/v2/campaigns/{campaign_id}/results/targets/{metric}": {"value": 0.02},
        "POST /api/v2/campaigns/{campaign_id}/results/sources/{source}/preview": days,
        "POST /api/v2/campaigns/{campaign_id}/results/sources/{source}/imports": {
            **days,
            "fingerprint": "x",
        },
        "PUT /api/v2/campaigns/{campaign_id}/landing-page": {"url": "https://example.com"},
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/refine": {
            "base_version": 1,
            "instruction": "Shorter",
        },
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/options": {
            "base_version": 1,
            "part": "name",
        },
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/options/{options_id}/pick": {
            "base_version": 1,
            "option": 0,
        },
        "POST /api/v2/campaigns/{campaign_id}/assistant/messages": {"question": "Hello?"},
        "POST /api/v2/campaigns/{campaign_id}/assistant/proposals/{proposal_id}/apply": {
            "revision": 1
        },
        "POST /api/v2/campaigns/{campaign_id}/facts": {**FACT},
        "PUT /api/v2/campaigns/{campaign_id}/facts/{fact_id}": {**FACT, "revision": 1},
        "POST /api/v2/campaigns/{campaign_id}/facts/{fact_id}/replace": {
            "revision": 1,
            "content_id": email,
            "base_version": 1,
        },
        "POST /api/v2/campaigns/{campaign_id}/facts/{fact_id}/replace-in-brief": {
            "revision": 1,
            "campaign_revision": 1,
        },
        "POST /api/v2/campaigns/{campaign_id}/sources": {**SOURCE},
        "PUT /api/v2/campaigns/{campaign_id}/sources/{source_id}": {**SOURCE, "revision": 1},
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/accepted": {"quote": "9 EUR"},
        "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/approval": {"version": 1},
        "POST /api/v2/campaigns/{campaign_id}/status": {"status": "active", "revision": 1},
    }
    # Something for each address to find, if it looked in the wrong place.
    url = f"/api/v2/campaigns/{campaign['id']}"
    sheet = client.post(f"{url}/facts", json=FACT, headers=A).json()
    accepted = client.post(f"{url}/content/{email}/accepted", json={"quote": "9 EUR"}, headers=A)
    ids = {"fact_id": sheet["facts"][0]["id"], "accepted_id": accepted.json()["accepted"][0]["id"]}
    given = client.post(f"{url}/sources", json=SOURCE, headers=A).json()
    ids["source_id"] = given["sources"][0]["id"]
    ids |= {"import_id": "p", "metric": "ctr", "file": "ads.csv", "source": "ga4"}
    campaign = client.get(url, headers=A).json()
    # The key of another tenant, and the owner of a team on the data of that key.
    owner = as_member(join(quick(platform), "Eve", scope=scope_for(BETA))[1])
    checked = 0
    for method, path in _operations(client):
        if "{campaign_id}" not in path:
            continue
        url = path.format_map(_Ids(ids, campaign_id=campaign["id"], content_id=email))
        params = {"old": 1, "new": 1, "first": "ads-1-v1", "second": "ads-2-v1"}
        params |= {"revision": 1, "version": 1}
        body = bodies.get(f"{method} {path}")
        for headers in (B, owner):
            answer = client.request(method, url, params=params, json=body, headers=headers)
            _error(answer, 404, "not_found")
        checked += 1
    assert checked >= 24
    assert client.get("/api/v2/campaigns", headers=B).json()["campaigns"] == []
    assert client.get(f"/api/v2/campaigns/{campaign['id']}", headers=A).json() == campaign


# --------------------------------------------------------------------------- #
# Browser sessions
# --------------------------------------------------------------------------- #
def test_a_key_is_exchanged_for_a_cookie(client: TestClient) -> None:
    campaign = _create(client)
    answer = client.post("/api/v2/session", headers=A)
    assert answer.status_code == 200
    cookie = answer.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/v2;" in cookie
    assert "Secure" not in cookie and ALPHA not in cookie
    assert answer.json()["user"] == "api_key" and answer.json()["simulated"] is True
    session = client.get("/api/v2/session").json()
    assert session["expires_at"] == answer.json()["expires_at"] is not None
    # The session is the key's tenant, and it needs no key any more.
    url = f"/api/v2/campaigns/{campaign['id']}"
    assert client.get(url).json()["id"] == campaign["id"]
    change = {"revision": 1, "name": "From the browser"}
    assert client.patch(url, json=change, headers=WEB).json()["name"] == "From the browser"
    assert client.delete("/api/v2/session", headers=WEB).status_code == 204
    _error(client.get(url), 401, "unauthorized")


def test_the_cookie_is_secure_on_https(platform: Platform) -> None:
    with _client(platform, base_url="https://testserver") as client:
        assert "Secure" in client.post("/api/v2/session", headers=A).headers["set-cookie"]


def test_signing_out_ends_the_session_on_the_server(client: TestClient) -> None:
    client.post("/api/v2/session", headers=A)
    token = client.cookies["cf_session"]
    client.delete("/api/v2/session", headers=WEB)
    client.cookies.set("cf_session", token, path="/api/v2")
    _error(client.get("/api/v2/campaigns"), 401, "unauthorized")


def test_a_change_with_the_cookie_needs_the_header(client: TestClient) -> None:
    """A form on another page can send the cookie from the same site, but not a header."""
    client.post("/api/v2/session", headers=A)
    body = {"name": "Forged"}
    _error(client.post("/api/v2/campaigns", json=body), 403, "missing_header")
    _error(client.delete("/api/v2/session"), 403, "missing_header")
    assert client.get("/api/v2/campaigns").json()["campaigns"] == []
    # The server gives no other origin permission to send it.
    preflight = client.options(
        "/api/v2/campaigns",
        headers={
            "Origin": "http://127.0.0.1:9999",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-cf-client",
        },
    )
    assert "access-control-allow-origin" not in preflight.headers


def test_a_session_does_not_open_version_1(client: TestClient) -> None:
    client.post("/api/v2/session", headers=A)
    token = client.cookies["cf_session"]
    answer = client.get("/api/v1/agents", headers={**_cookie(token), **WEB})
    _error(answer, 401, "unauthorized")


def test_a_wrong_key_with_a_good_session_is_still_wrong(client: TestClient) -> None:
    client.post("/api/v2/session", headers=A)
    headers = {"X-API-Key": "wrong-key-0123456789"}
    _error(client.get("/api/v2/campaigns", headers=headers), 401, "unauthorized")


def test_signing_in_has_the_limit_on_wrong_keys(platform: Platform) -> None:
    links = LoginLinks()
    with _client(platform, links=links) as client:
        for n in range(5):
            wrong = {"X-API-Key": f"wrong-key-{n}-0123456789"}
            _error(client.post("/api/v2/session", headers=wrong), 401, "unauthorized")
            token = {"X-CF-Login-Token": f"guess-{n}"}
            _error(client.post("/api/v2/session", headers=token), 401, "unauthorized")
        for headers in (A, {"X-CF-Login-Token": links.issue(Scope.local())}):
            _error(client.post("/api/v2/session", headers=headers), 429, "rate_limited")


def test_the_web_app_has_more_requests_than_a_key_and_its_own_count(tmp_path: Path) -> None:
    """One page takes about five requests. A person who opened 24 pages in a minute was shut out."""
    platform = Platform(_settings(tmp_path, api_rate_limit=2))
    with _client(platform) as client:
        key = {"X-API-Key": ALPHA}
        assert client.post("/api/v2/session", headers=key).status_code == 200
        assert client.get("/api/v2/campaigns", headers=key).status_code == 200
        refused = client.get("/api/v2/campaigns", headers=key)
        assert refused.status_code == 429 and "the limit is 2 per minute" in refused.text
        assert [client.get("/api/v2/campaigns").status_code for _ in range(10)] == [200] * 10
        refused = client.get("/api/v2/campaigns")
        assert refused.status_code == 429 and "the limit is 10 per minute" in refused.text
        assert int(refused.headers["Retry-After"]) > 0
    platform.close()


def test_an_expired_session_does_not_block_the_browser(client: TestClient) -> None:
    """A page that is left open goes on polling. Its old cookie is no guess of a key."""
    for _ in range(12):
        answer = client.get("/api/v2/campaigns", headers=_cookie("expired"))
        _error(answer, 401, "unauthorized")
    assert client.post("/api/v2/session", headers=A).status_code == 200


def test_a_broken_cookie_is_no_session(client: TestClient) -> None:
    for cookie in ("cf_session", "cf_session=", "=;;=,\x7f", "other=1"):
        answer = client.get("/api/v2/campaigns", headers={"Cookie": cookie})
        _error(answer, 401, "unauthorized")


def test_a_session_ends_after_a_week(platform: Platform) -> None:
    start = datetime(2026, 12, 29, tzinfo=timezone.utc)
    moment = [start]
    sessions = SessionService(platform.sessions._store, clock=lambda: moment[0])
    token, session = sessions.open(Scope.local())
    assert session.expires_at == start + timedelta(days=7)
    moment[0] = start + timedelta(days=6, hours=23)
    assert sessions.find(token) == session
    moment[0] = start + timedelta(days=7)
    assert sessions.find(token) is None


def test_a_session_ends_with_its_key(tmp_path: Path) -> None:
    first = Platform(_settings(tmp_path))
    with _client(first) as client:
        client.post("/api/v2/session", headers=A)
        token = client.cookies["cf_session"]
    second = Platform(_settings(tmp_path))
    with _client(second) as client:  # it survives a restart
        assert client.get("/api/v2/session", headers=_cookie(token)).status_code == 200
    third = Platform(_settings(tmp_path, api_keys=BETA))
    with _client(third) as client:
        answer = client.get("/api/v2/session", headers=_cookie(token))
        _error(answer, 401, "unauthorized")


def test_a_sign_in_link_works_once_and_only_on_a_local_server(tmp_path: Path) -> None:
    settings = _settings(tmp_path, api_keys=None)
    links = LoginLinks()
    link = {"X-CF-Login-Token": links.issue(Scope.local())}
    local = Platform(settings)
    with _client(local, links=links) as client:
        _error(client.get("/api/v2/campaigns", headers=link), 401, "unauthorized")
        assert client.post("/api/v2/session", headers=link).json()["user"] == "local"
        assert client.get("/api/v2/campaigns").status_code == 200
        token = client.cookies["cf_session"]
        _error(client.post("/api/v2/session", headers=link), 401, "unauthorized")
        _error(client.get("/api/v1/agents"), 401, "unauthorized")
    public = Platform(settings)
    with _client(public) as client:  # the same database behind a server for others
        answer = client.get("/api/v2/campaigns", headers=_cookie(token))
        _error(answer, 401, "unauthorized")
        _error(client.post("/api/v2/session", headers=link), 401, "unauthorized")


# --------------------------------------------------------------------------- #
# The web app
# --------------------------------------------------------------------------- #
@pytest.fixture
def built(tmp_path: Path) -> Path:
    root = tmp_path / "web_dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>App</title>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("1", encoding="utf-8")
    return root


def test_the_app_is_served_beside_the_api(platform: Platform, built: Path) -> None:
    with _client(platform, web_root=built) as client:
        for path in (
            "/",
            "/login",
            "/join",
            "/campaigns/new",
            "/campaigns/cmp-1/content/itm-1",
            "/brands",
            "/brands/new",
            "/audiences",
            "/runs",
            "/runs/run-1/steps/plan",
            "/settings",
            "/webhook",
        ):
            page = client.get(path)
            assert page.status_code == 200 and "<title>App</title>" in page.text
            policy = page.headers["content-security-policy"]
            assert "default-src 'none'" in policy and "unsafe" not in policy
            assert page.headers["cache-control"] == "no-cache"
        assert client.get("/assets/app.js").text == "1"
        assert client.get("/assets/../index.html").status_code == 404
        for path in ("/api/v2/nothing", "/api/nothing"):
            _error(client.get(path, headers=A), 404, "not_found")
        _error(client.get("/nothing"), 404, "not_found")
        assert client.get("/health").json()["status"] == "ok"
        assert "/login" not in client.get("/openapi.json").json()["paths"]


def test_every_page_of_the_app_opens_by_its_address(platform: Platform, built: Path) -> None:
    """A page that only works after a click is missing for everybody who has its link."""
    app = Path(__file__).resolve().parents[1] / "web" / "src" / "app.tsx"
    pages = re.findall(r'path: "(/[^"]*)"', app.read_text(encoding="utf-8"))
    assert len(pages) > 10
    with _client(platform, web_root=built) as client:
        for page in pages:
            assert client.get(re.sub(r":\w+", "x", page)).status_code == 200, page


def test_the_files_of_the_app_are_compressed_and_the_data_is_not(
    platform: Platform, built: Path
) -> None:
    (built / "assets" / "index-1.js").write_text("let a = 1;\n" * 5000, encoding="utf-8")
    with _client(platform, web_root=built) as client:
        script = client.get("/assets/index-1.js")
        assert script.headers["content-encoding"] == "gzip"
        assert script.num_bytes_downloaded < 5000
        assert script.headers["vary"] == "Accept-Encoding"
        assert "immutable" in script.headers["cache-control"]
        assert script.text.count("let a") == 5000
        plain = client.get("/assets/index-1.js", headers={"Accept-Encoding": "identity"})
        assert "content-encoding" not in plain.headers and plain.text == script.text
        # A file of an older build is gone, and the page does not come in its place.
        gone = client.get("/assets/index-0.js")
        assert gone.status_code == 404 and gone.headers["cache-control"] == "no-store"
        for path in ("/openapi.json", "/api/v2/campaign-types"):
            assert "content-encoding" not in client.get(path, headers=A).headers


def test_without_a_build_the_api_is_as_before(
    platform: Platform, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with _client(platform, web_root=tmp_path / "missing") as client:
        for path in ("/", "/login", "/assets/app.js"):
            _error(client.get(path), 404, "not_found")
    assert "Only the API is served." in caplog.text


def test_what_is_missing_depends_on_how_it_was_installed(tmp_path: Path) -> None:
    root = tmp_path / "src" / "campaign_forge" / "web_dist"
    assert "This installation has no web app" in web_module.how_to_get_the_app(root)
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").touch()
    assert "In the folder web/ run" in web_module.how_to_get_the_app(root)


def test_serve_needs_a_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(web_module.web_app_is_built, "__defaults__", (tmp_path,))
    assert cli_main(["serve"]) == 2
    assert "npm ci && npm run build" in " ".join(capsys.readouterr().out.split())
    with pytest.raises(SystemExit):
        cli_main(["serve", "--port", "99999"])


def test_serve_prints_the_link_of_a_running_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, built: Path
) -> None:
    """The real server on a free port: it answers, signs in with the link, and stops."""
    links: list[str] = []
    servers: list[uvicorn.Server] = []
    ready = threading.Event()
    init = uvicorn.Server.__init__

    def remember(self: uvicorn.Server, config: uvicorn.Config) -> None:
        init(self, config)
        servers.append(self)

    monkeypatch.setattr(uvicorn.Server, "__init__", remember)

    def announce(link: str) -> None:
        links.append(link)
        ready.set()

    settings = _settings(tmp_path, api_keys=None)
    thread = threading.Thread(
        target=serve_local, args=(settings,), kwargs={"port": 0, "announce": announce}
    )
    thread.start()
    try:
        assert ready.wait(20)
        address, _, token = links[0].partition("/login#token=")
        assert address.startswith("http://127.0.0.1:")
        request = urllib.request.Request(
            f"{address}/api/v2/session", method="POST", headers={"X-CF-Login-Token": token}
        )
        with urllib.request.urlopen(request, timeout=10) as answer:
            assert json.loads(answer.read())["user"] == "local"
    finally:
        servers[0].should_exit = True
        thread.join(20)
    assert not thread.is_alive()
