"""Signing in with a password and managing members over HTTP, and what an attacker tries there."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from campaign_forge.api import create_app, gate
from campaign_forge.api.browser import _warn_of_proxy
from campaign_forge.domain import Role, Scope
from campaign_forge.exceptions import CapacityError
from campaign_forge.orchestration.templates import get_template
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services import members as members_module
from tests.agent_helpers import EXAMPLE_BRIEF
from tests.member_helpers import PASSWORD, WEB, as_member, join, quick
from tests.test_api_v2 import ALPHA, _error, _settings
from tests.test_security_headers import _raw, _served

HERE = Scope.local()
NEW_PASSWORD = "another sentence with words"
SIGN_IN = "/api/v2/sign-in"


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = quick(Platform(_settings(tmp_path)))
    yield built
    built.close()


@pytest.fixture
def links() -> LoginLinks:
    return LoginLinks()


@pytest.fixture
def app(platform: Platform, links: LoginLinks) -> FastAPI:
    return create_app(platform.settings, platform=platform, links=links)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def patient(monkeypatch: pytest.MonkeyPatch) -> None:
    """The limit for one address has a test of its own."""
    monkeypatch.setattr(gate, "SIGN_INS_PER_MINUTE", 1000)


def _sign_in(client: TestClient, email: str, password: str = PASSWORD) -> Any:
    return client.post(SIGN_IN, json={"email": email, "password": password}, headers=WEB)


def _email(name: str) -> str:
    return f"{name.lower()}@example.com"


# --------------------------------------------------------------------------- #
# One person on this computer: nothing is different
# --------------------------------------------------------------------------- #
def test_without_members_nothing_is_asked(
    client: TestClient, platform: Platform, links: LoginLinks
) -> None:
    assert client.get(SIGN_IN).json() == {"password": False, "min_password": 15}
    token = links.issue(HERE)
    answer = client.post("/api/v2/session", headers={"X-CF-Login-Token": token})
    session = answer.json()
    assert (session["user"], session["name"], session["role"]) == ("local", None, None)
    assert session["has_members"] is False and "approve" in session["permissions"]
    created = client.post("/api/v2/campaigns", json={"name": "A"}, headers=WEB)
    assert created.status_code == 201
    entries = client.get(f"/api/v2/campaigns/{created.json()['id']}/activity").json()["entries"]
    assert [entry["person"] for entry in entries] == [None]


def test_the_user_of_the_computer_can_still_come_in_and_help(
    client: TestClient, platform: Platform, links: LoginLinks
) -> None:
    """For somebody whose only owner forgot the password."""
    ada, _ = join(platform, "Ada")
    client.post("/api/v2/session", headers={"X-CF-Login-Token": links.issue(HERE)})
    assert client.get("/api/v2/session").json()["has_members"] is True
    (member,) = client.get("/api/v2/members").json()
    assert member["name"] == "Ada" and member["you"] is False
    link = client.post(f"/api/v2/members/{ada.id}/link", headers=WEB).json()
    body = {"token": link["token"], "password": NEW_PASSWORD}
    assert client.post(f"{SIGN_IN}/link/password", json=body, headers=WEB).json()["name"] == "Ada"


# --------------------------------------------------------------------------- #
# The way of a new member
# --------------------------------------------------------------------------- #
def test_from_the_invitation_to_the_first_text(client: TestClient, platform: Platform) -> None:
    _, token = join(platform, "Ada")
    owner = as_member(token)
    # The data is that of this computer. Its folders are for the user of the computer only.
    assert client.get("/api/v2/settings", headers=owner).json()["location"] is None
    invitation = {"name": "Bea Blum", "email": "Bea@Example.com", "role": "editor"}
    invited = client.post("/api/v2/members", json=invitation, headers=owner)
    assert invited.status_code == 201, invited.text
    link = invited.json()
    assert link["member"]["joined"] is False and link["member"]["link_expires_at"]
    _error(_sign_in(client, "bea@example.com"), 403, "wrong_password")

    read = client.post(f"{SIGN_IN}/link", json={"token": link["token"]}, headers=WEB)
    assert read.json() == {
        "name": "Bea Blum",
        "email": "bea@example.com",
        "role": "editor",
        "joined": False,
    }
    assert client.get(SIGN_IN).json()["password"] is True  # of Ada
    body = {"token": link["token"], "password": "short"}
    _error(client.post(f"{SIGN_IN}/link/password", json=body, headers=WEB), 422, "weak_password")
    body["password"] = PASSWORD
    joined = client.post(f"{SIGN_IN}/link/password", json=body, headers=WEB)
    assert joined.status_code == 200 and joined.json()["name"] == "Bea Blum"
    assert joined.json()["permissions"] == ["edit", "read"]
    cookie = joined.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/v2;" in cookie

    created = client.post("/api/v2/campaigns", json={"name": "Summer"}, headers=WEB)
    entries = client.get(f"/api/v2/campaigns/{created.json()['id']}/activity").json()["entries"]
    assert [entry["person"] for entry in entries] == ["Bea Blum"]
    # The link was used, so it is worth nothing to whoever finds it later.
    _error(client.post(f"{SIGN_IN}/link/password", json=body, headers=WEB), 404, "not_found")

    listed = client.get("/api/v2/members", headers=owner).json()
    assert [(row["name"], row["joined"], row["you"]) for row in listed] == [
        ("Ada", True, True),
        ("Bea Blum", True, False),
    ]
    assert "password" not in json.dumps(listed) and "token" not in json.dumps(listed)


def test_a_member_signs_in_changes_the_password_and_leaves(
    client: TestClient, platform: Platform
) -> None:
    join(platform, "Ada")
    assert client.get(SIGN_IN).json()["password"] is True
    assert _sign_in(client, " ADA@example.com ").json()["role"] == "owner"
    other = TestClient(client.app)
    assert _sign_in(other, _email("Ada")).status_code == 200

    url = "/api/v2/session/password"
    wrong = client.put(url, json={"current": "not it, sorry", "new": NEW_PASSWORD}, headers=WEB)
    _error(wrong, 403, "wrong_password")
    body = {"current": PASSWORD, "new": NEW_PASSWORD}
    assert client.put(url, json=body, headers=WEB).status_code == 200
    assert client.get("/api/v2/session").json()["name"] == "Ada"  # this browser goes on
    _error(other.get("/api/v2/session"), 401, "unauthorized")
    (session,) = client.get("/api/v2/sessions").json()
    assert session["current"] is True

    assert client.delete("/api/v2/session", headers=WEB).status_code == 204
    _error(client.get("/api/v2/campaigns"), 401, "unauthorized")


def test_only_a_member_has_a_password_to_change(client: TestClient, links: LoginLinks) -> None:
    client.post("/api/v2/session", headers={"X-CF-Login-Token": links.issue(HERE)})
    body = {"current": PASSWORD, "new": NEW_PASSWORD}
    _error(client.put("/api/v2/session/password", json=body, headers=WEB), 409, "conflict")


# --------------------------------------------------------------------------- #
# Changes while a page is open
# --------------------------------------------------------------------------- #
def test_a_new_role_counts_from_the_next_request_on(client: TestClient, platform: Platform) -> None:
    _, token = join(platform, "Ada")
    bea, of_bea = join(platform, "Bea", Role.APPROVER)
    page, url = as_member(of_bea), f"/api/v2/members/{bea.id}"
    campaign = client.post("/api/v2/campaigns", json={"name": "A"}, headers=page).json()
    change = {"revision": 1, "name": "B"}

    client.patch(url, json={"role": "viewer"}, headers=as_member(token))
    refused = client.patch(f"/api/v2/campaigns/{campaign['id']}", json=change, headers=page)
    assert "viewer" in _error(refused, 403, "forbidden")["message"]
    assert client.get("/api/v2/session", headers=page).json()["permissions"] == ["read"]

    client.patch(url, json={"role": "owner"}, headers=as_member(token))
    assert client.get("/api/v2/members", headers=page).status_code == 200


def test_a_removed_member_with_an_open_page_is_out(client: TestClient, platform: Platform) -> None:
    _, token = join(platform, "Ada")
    bea, of_bea = join(platform, "Bea", Role.EDITOR)
    assert client.get("/api/v2/campaigns", headers=as_member(of_bea)).status_code == 200
    removed = client.delete(f"/api/v2/members/{bea.id}", headers=as_member(token))
    assert removed.status_code == 204
    for method, url in (("GET", "/api/v2/campaigns"), ("POST", "/api/v2/campaigns")):
        answer = client.request(method, url, json={"name": "A"}, headers=as_member(of_bea))
        _error(answer, 401, "unauthorized")


def test_the_last_owner_cannot_step_down(client: TestClient, platform: Platform) -> None:
    ada, token = join(platform, "Ada")
    join(platform, "Bea", Role.APPROVER)
    url, headers = f"/api/v2/members/{ada.id}", as_member(token)
    _error(client.patch(url, json={"role": "viewer"}, headers=headers), 409, "conflict")
    _error(client.delete(url, headers=headers), 409, "conflict")
    assert client.get("/api/v2/session", headers=headers).json()["role"] == "owner"


# --------------------------------------------------------------------------- #
# What an attacker tries
# --------------------------------------------------------------------------- #
def test_a_session_from_before_the_sign_in_is_over(client: TestClient, platform: Platform) -> None:
    """Session fixation: whoever put a session into the browser cannot go on with it."""
    join(platform, "Ada")
    _, planted = join(platform, "Eve", Role.VIEWER)
    body = {"email": _email("Ada"), "password": PASSWORD}
    answer = client.post(SIGN_IN, json=body, headers=as_member(planted))
    assert answer.status_code == 200 and planted not in answer.headers["set-cookie"]
    assert platform.sessions.find(planted) is None


def test_a_member_cannot_get_a_session_without_a_role(
    client: TestClient, platform: Platform
) -> None:
    """``POST /session`` opens one for the workspace itself, which may do everything."""
    join(platform, "Ada")
    _, viewer = join(platform, "Vera", Role.VIEWER)
    before = len(platform.sessions.open_sessions(HERE))
    _error(client.post("/api/v2/session", headers=as_member(viewer)), 409, "conflict")
    assert len(platform.sessions.open_sessions(HERE)) == before
    # Next to a cookie, a key still counts for what it is.
    both = {**as_member(viewer), "X-API-Key": ALPHA}
    assert client.get("/api/v2/session", headers=both).json()["user"] == "api_key"


@pytest.mark.parametrize("path", ["", "/link", "/link/password"])
def test_another_site_cannot_sign_a_browser_in(
    client: TestClient, platform: Platform, path: str
) -> None:
    """A form cannot send the header, and a script of another site is not allowed to."""
    ada, _ = join(platform, "Ada")
    link = platform.members.new_link(HERE, ada.id)
    body = {
        "": {"email": ada.email, "password": PASSWORD},
        "/link": {"token": link.token},
        "/link/password": {"token": link.token, "password": NEW_PASSWORD},
    }[path]
    answer = client.post(f"{SIGN_IN}{path}", json=body)
    _error(answer, 403, "missing_header")
    assert "set-cookie" not in answer.headers and platform.members.of_link(link.token)


def test_a_change_of_a_member_needs_the_header_too(client: TestClient, platform: Platform) -> None:
    ada, token = join(platform, "Ada")
    cookie = {"Cookie": f"cf_session={token}"}
    body = {"name": "Eve", "email": "eve@example.com", "role": "owner"}
    _error(client.post("/api/v2/members", json=body, headers=cookie), 403, "missing_header")
    answer = client.post(f"/api/v2/members/{ada.id}/link", headers=cookie)
    _error(answer, 403, "missing_header")
    body = {"current": PASSWORD, "new": NEW_PASSWORD}
    answer = client.put("/api/v2/session/password", json=body, headers=cookie)
    _error(answer, 403, "missing_header")


def test_a_key_cannot_make_a_member_who_outlives_it(client: TestClient, platform: Platform) -> None:
    body = {"name": "Eve", "email": "eve@example.com", "role": "owner"}
    refused = client.post("/api/v2/members", json=body, headers={"X-API-Key": ALPHA})
    assert "signed in with a password" in _error(refused, 403, "forbidden")["message"]
    client.post("/api/v2/session", headers={"X-API-Key": ALPHA})  # nor its browser
    _error(client.post("/api/v2/members", json=body, headers=WEB), 403, "forbidden")
    assert platform.members.everybody() == []


def test_a_team_goes_on_when_its_key_is_replaced(tmp_path: Path) -> None:
    """The key is taken away from who has left, and the members keep their campaigns."""
    before = quick(Platform(_settings(tmp_path)))
    _, ada = join(before, "Ada", scope=gate.scope_for(ALPHA))
    program, _ = before.sessions.open(gate.scope_for(ALPHA))
    before.close()
    after = quick(Platform(_settings(tmp_path, api_keys="key-new-0123456789")))
    client = TestClient(create_app(after.settings, platform=after))
    assert client.get("/api/v2/session", headers=as_member(ada)).json()["name"] == "Ada"
    assert _sign_in(client, _email("Ada")).status_code == 200
    _error(client.get("/api/v2/session", headers=as_member(program)), 401, "unauthorized")
    after.close()


def test_no_answer_and_no_line_of_the_log_has_a_secret(
    client: TestClient, platform: Platform, caplog: pytest.LogCaptureFixture
) -> None:
    ada, token = join(platform, "Ada")
    link = platform.members.new_link(HERE, ada.id)
    with caplog.at_level("DEBUG"):
        answers = [
            _sign_in(client, ada.email),
            _sign_in(client, ada.email, NEW_PASSWORD),
            client.post(f"{SIGN_IN}/link", json={"token": link.token}, headers=WEB),
            client.post(
                f"{SIGN_IN}/link/password",
                json={"token": link.token, "password": NEW_PASSWORD, "more": 1},
                headers=WEB,
            ),
            client.get("/api/v2/settings", headers=as_member(token)),
        ]
    assert answers[3].status_code == 422
    for answer in answers:
        assert answer.headers["cache-control"] == "no-store"
        for secret in (PASSWORD, NEW_PASSWORD, link.token, str(platform.settings.memory_db)):
            assert secret not in answer.text and secret not in caplog.text


def test_only_an_approver_goes_past_a_step_that_waits(
    client: TestClient, platform: Platform
) -> None:
    definition = get_template("ad-pack")
    steps = [s.model_copy(update={"approval": s.id == "ads"}) for s in definition.steps]
    gated = definition.model_copy(update={"steps": tuple(steps)})
    platform.engine.start(gated, {"brief": EXAMPLE_BRIEF}, scope=HERE, run_id="run-1")
    join(platform, "Ada")
    _, token = join(platform, "Bea", Role.EDITOR)
    run, headers = "/api/v2/runs/run-1", as_member(token)
    answer = client.post(f"{run}/steps/ads/approve", json={}, headers=headers)
    assert "approver" in _error(answer, 403, "forbidden")["message"]
    _error(client.post(f"{run}/steps/ads/reject", json={}, headers=headers), 403, "forbidden")
    _error(client.post(f"{run}/resume", headers=headers), 409, "conflict")
    assert client.get(run, headers=headers).json()["status"] == "waiting_for_approval"

    _, approver = join(platform, "Cleo", Role.APPROVER)
    body = {"comment": "Fits the brief"}
    client.post(f"{run}/steps/ads/approve", json=body, headers=as_member(approver))
    assert platform.runs.wait()
    step = next(s for s in client.get(run, headers=headers).json()["steps"] if s["id"] == "ads")
    assert step["detail"] == "approved by Cleo: Fits the brief"


# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #
def test_too_many_attempts_for_one_account_say_when_to_come_back(
    client: TestClient, platform: Platform
) -> None:
    _, token = join(platform, "Ada")
    answers = [
        _sign_in(client, _email("Ada"), "not the right password")
        for _ in range(members_module.ATTEMPTS + 1)
    ]
    assert {answer.status_code for answer in answers[:-1]} == {403}
    error = _error(answers[-1], 429, "rate_limited")
    assert 0 < int(answers[-1].headers["Retry-After"]) <= 15 * 60
    assert "minute" in error["message"]
    # Whoever is signed in does not notice.
    assert client.get("/api/v2/campaigns", headers=as_member(token)).status_code == 200


def test_a_crowd_that_signs_in_is_told_to_wait(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(password: str, stored: str | None) -> bool:
        raise CapacityError("Many people sign in at this moment. Try again in a minute.")

    monkeypatch.setattr(platform.members.passwords, "verify", full)
    _error(_sign_in(client, _email("Ada")), 503, "at_capacity")


def test_a_slow_hash_holds_nobody_else_up(
    app: FastAPI, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It runs in a thread, so the server answers everybody else meanwhile."""
    _, token = join(platform, "Ada")
    started, go = threading.Event(), threading.Event()

    def slow(password: str, stored: str | None) -> bool:
        started.set()
        go.wait(20)
        return False

    monkeypatch.setattr(platform.members.passwords, "verify", slow)
    body = json.dumps({"email": _email("Ada"), "password": PASSWORD})
    with _served(app) as port:
        waiting = threading.Thread(target=_post, args=(port, SIGN_IN, body))
        waiting.start()
        try:
            assert started.wait(10)
            begin = time.monotonic()
            answer = _raw(
                port,
                "GET /api/v2/session HTTP/1.1\nHost: x\nConnection: close\n"
                f"Cookie: cf_session={token}\n\n",
            )
            assert answer.startswith("HTTP/1.1 200") and time.monotonic() - begin < 10
        finally:
            go.set()
            waiting.join(20)


# --------------------------------------------------------------------------- #
# The real server, directly and behind a proxy
# --------------------------------------------------------------------------- #
def _post(port: int, path: str, body: str, *headers: str) -> str:
    lines = [
        f"POST {path} HTTP/1.1",
        "Host: x",
        "Connection: close",
        "Content-Type: application/json",
        "X-CF-Client: web",
        f"Content-Length: {len(body.encode())}",
        *headers,
    ]
    return _raw(port, "\n".join(lines) + "\n\n", body.encode())


def _attempt(port: int, n: int, *headers: str) -> str:
    """Every attempt is for another account, so only the limit for the client counts."""
    body = json.dumps({"email": f"n{n}@example.com", "password": "not the right password"})
    return _post(port, SIGN_IN, body, *headers).partition("\r\n")[0]


@pytest.fixture
def strict(monkeypatch: pytest.MonkeyPatch, patient: None) -> None:
    monkeypatch.setattr(gate, "SIGN_INS_PER_MINUTE", 5)


def test_a_forged_address_does_not_get_around_the_limit(strict: None, app: FastAPI) -> None:
    """Nobody is trusted here: whatever a client says about its address, it is one client."""
    with _served(app, forwarded_allow_ips="192.0.2.1") as port:
        answers = [_attempt(port, n, f"X-Forwarded-For: 198.51.100.{n}") for n in range(7)]
        answers.append(_attempt(port, 8, "Forwarded: for=198.51.100.99", "X-Real-IP: 9.9.9.9"))
    assert ["403" in answer for answer in answers] == [True] * 5 + [False] * 3
    assert all("429" in answer for answer in answers[5:])


def test_behind_a_proxy_that_is_trusted_each_client_has_its_own_limit(
    strict: None, app: FastAPI
) -> None:
    with _served(app, forwarded_allow_ips="127.0.0.1") as port:
        for n in range(6):  # what the client made up stands on the left of what the proxy saw
            last = _attempt(port, n, f"X-Forwarded-For: 203.0.113.{n}, 198.51.100.7")
        assert "429" in last
        assert "403" in _attempt(port, 7, "X-Forwarded-For: 198.51.100.8")


def test_another_address_of_the_same_ipv6_network_is_the_same_client(
    strict: None, app: FastAPI
) -> None:
    """A proxy such as Tailscale Funnel names the client's IPv6 address, and one connection
    has a whole /64 network of them: a new one for every attempt must not help."""
    with _served(app, forwarded_allow_ips="127.0.0.1") as port:
        answers = [
            _attempt(port, n, f"X-Forwarded-For: 2001:db8:aa:bb::{n + 1:x}") for n in range(7)
        ]
        assert ["403" in answer for answer in answers] == [True] * 5 + [False] * 2
        assert all("429" in answer for answer in answers[5:])
        # The network beside it is another client.
        assert "403" in _attempt(port, 8, "X-Forwarded-For: 2001:db8:aa:bc::1")


@pytest.mark.parametrize("trusted", ["127.0.0.1", "192.0.2.1"])
def test_the_cookie_is_secure_behind_https_and_works_without_it(
    app: FastAPI, platform: Platform, trusted: str
) -> None:
    """A cookie with ``Secure`` is not kept by every browser on http://127.0.0.1."""
    _warn_of_proxy.cache_clear()
    join(platform, "Ada")
    body = json.dumps({"email": _email("Ada"), "password": PASSWORD})
    with _served(app, forwarded_allow_ips=trusted) as port:
        behind = _post(port, SIGN_IN, body, "X-Forwarded-Proto: https")
        plain = _post(port, SIGN_IN, body)
    for answer, secure in ((behind, True), (plain, False)):
        assert answer.startswith("HTTP/1.1 200")
        (cookie,) = (one for one in answer.split("\r\n") if one.lower().startswith("set-cookie"))
        assert ("; Secure" in cookie) is secure and "HttpOnly" in cookie


# --------------------------------------------------------------------------- #
# Two people and one campaign
# --------------------------------------------------------------------------- #
def test_two_members_do_not_overwrite_each_other(client: TestClient, platform: Platform) -> None:
    _, ada = join(platform, "Ada")
    _, bea = join(platform, "Bea", Role.EDITOR)
    created = client.post("/api/v2/campaigns", json={"name": "A"}, headers=as_member(ada)).json()
    url = f"/api/v2/campaigns/{created['id']}"
    first = client.patch(url, json={"revision": 1, "name": "By Bea"}, headers=as_member(bea))
    assert first.status_code == 200
    late = client.patch(url, json={"revision": 1, "name": "By Ada"}, headers=as_member(ada))
    assert "was changed by Bea after" in _error(late, 409, "conflict")["message"]
    assert client.get(url, headers=as_member(ada)).json()["name"] == "By Bea"


def test_a_conflict_about_what_they_share_names_who_was_first(
    client: TestClient, platform: Platform
) -> None:
    """A fact and a source of a campaign, an audience and a brand."""
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.EDITOR)))
    created = client.post("/api/v2/campaigns", json={"name": "A"}, headers=ada).json()
    url = f"/api/v2/campaigns/{created['id']}"
    price = {"label": "Price", "kind": "price", "value": "29 EUR"}
    survey = {"title": "Survey", "text": "Cold water."}
    people = {"name": "Commuters", "description": "By train"}
    voice = {"name": "EcoSip", "voice": "plain"}
    (fact,) = client.post(f"{url}/facts", json=price, headers=ada).json()["facts"]
    (source,) = client.post(f"{url}/sources", json=survey, headers=ada).json()["sources"]
    audience = client.post("/api/v2/audiences", json={"profile": people}, headers=ada).json()
    brand = client.post("/api/v2/brands", json=voice, headers=ada).json()

    # Both have read what Ada made, and Bea is the first to save a change.
    changes = {
        f"{url}/facts/{fact['id']}": {**price, "value": "31 EUR", "revision": 1},
        f"{url}/sources/{source['id']}": {**survey, "text": "Warm water.", "revision": 1},
        f"/api/v2/audiences/{audience['id']}": {
            "profile": {**people, "description": "By bus"},
            "revision": 1,
        },
        f"/api/v2/brands/{brand['id']}": {
            "profile": {**voice, "voice": "warm"},
            "base": brand["version"],
        },
    }
    for address, body in changes.items():
        assert client.put(address, json=body, headers=bea).status_code == 200, address
        late = _error(client.put(address, json=body, headers=ada), 409, "conflict")
        assert " was changed by Bea after you opened it" in late["message"], address
