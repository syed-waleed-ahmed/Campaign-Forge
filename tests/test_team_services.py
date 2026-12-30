"""A team and the services of its server: who sent something to Buffer or Brevo, what the
members share when a service is asked, and what they hear of others on the server (ADR-073).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.domain import Role, Scope
from campaign_forge.exceptions import CapacityError, ToolError
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.brand_draft import MAX_READING
from campaign_forge.services.results_sources import Questions
from campaign_forge.tools.google_analytics import GoogleAnalytics
from tests import campaign_data
from tests.fake_google import PROPERTY, FakeGoogle, account
from tests.fake_services import BREVO_KEY, BUFFER_KEY, FakeServices, Trouble, fake_services
from tests.member_helpers import PASSWORD, as_member, join, quick
from tests.test_api_v2 import BETA, _error, _settings

HERE = Scope.local()
DAYS = {"first_day": "2026-01-01", "last_day": "2026-01-31"}
#: "Summer sale" is the campaign of these tests, and the winter sale is not in the app.
VISITS = [
    ("2026-01-05", "summer-sale", "ads-1-v1", 40, 3.0),
    ("2026-01-05", "winter-sale", "ads-1-v1", 7, 0.0),
]


@pytest.fixture
def fake() -> Iterator[FakeServices]:
    with fake_services() as services:
        yield services


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle(VISITS)


def _platform(folder: Path, fake: FakeServices, google: FakeGoogle, **settings: Any) -> Platform:
    client = GoogleAnalytics(PROPERTY, account, transport=google.transport)
    built = Platform(_settings(folder, **settings), clients=fake.clients(), google_analytics=client)
    return quick(built)


@pytest.fixture
def platform(tmp_path: Path, fake: FakeServices, google: FakeGoogle) -> Iterator[Platform]:
    built = _platform(tmp_path, fake, google, api_rate_limit=1000)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> TestClient:
    """Without the background of a server: a test makes each attempt to send itself."""
    return TestClient(create_app(platform.settings, platform=platform, links=LoginLinks()))


class Texts:
    """A campaign with approved posts and emails in a workspace, and the way to send them."""

    def __init__(self, platform: Platform, client: TestClient, scope: Scope = HERE) -> None:
        self.platform, self.client = platform, client
        self.id = campaign_data.campaign(platform, scope=scope)
        self.url = f"/api/v2/campaigns/{self.id}"
        self.social, self.email = (
            campaign_data.item_id(platform, self.id, name, scope) for name in ("social", "email")
        )
        for item in (self.social, self.email):
            platform.launch.approve(scope, self.id, item, version=1)

    def address(self, service: str, part: int = 1) -> str:
        item = self.social if service == "buffer" else self.email
        return f"{self.url}/content/{item}/parts/{part}/{service}"

    def send(self, service: str, headers: dict[str, str], part: int = 1, **more: Any) -> Any:
        to = {"channel_id": "li"} if service == "buffer" else {"sender_id": 7}
        body = {"version": 1, **to, **more}
        return self.client.post(self.address(service, part), json=body, headers=headers)

    def entries(self, headers: dict[str, str]) -> list[dict[str, Any]]:
        answer = self.client.get(f"{self.url}/activity", headers=headers)
        found: list[dict[str, Any]] = answer.json()["entries"]
        return found


# --------------------------------------------------------------------------- #
# Who sent it
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("service", ["buffer", "brevo"])
def test_every_delivery_says_who_sent_it(
    platform: Platform, client: TestClient, fake: FakeServices, service: str
) -> None:
    texts = Texts(platform, client)
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.APPROVER)))
    here = as_member(platform.sessions.open(HERE)[0])
    connectors = platform.connectors

    first = texts.send(service, ada).json()
    assert first["sent_by"] == "Ada" and connectors.send_next()
    second = texts.send(service, bea, after=first["id"]).json()
    assert second["sent_by"] == "Bea" and connectors.send_next()
    fake.trouble.append(Trouble(cut=True))
    texts.send(service, bea, part=2)
    assert connectors.send_next()
    fake.keys = {"buffer": "another", "brevo": "another"}
    texts.send(service, ada, part=3)
    assert connectors.send_next()
    fake.keys = {"buffer": BUFFER_KEY, "brevo": BREVO_KEY}
    assert texts.send(service, here, part=3).json()["sent_by"] is None  # who has the computer
    assert connectors.send_next()

    listed = client.get("/api/v2/deliveries", headers=ada).json()["items"]
    assert [(d["part"], d["sent_by"], d["status"]) for d in listed] == [
        (3, None, "delivered"),
        (3, "Ada", "failed"),
        (2, "Bea", "unknown"),
        (1, "Bea", "delivered"),
        (1, "Ada", "delivered"),
    ]
    stand = client.get(f"{texts.url}/deliveries", headers=ada).json()
    assert [(d["part"], d["sent_by"]) for d in stand] == [(3, None), (2, "Bea"), (1, "Bea")]
    offer = client.get(texts.address(service), params={"version": 1}, headers=ada).json()
    places = [offer] if service == "brevo" else offer["channels"]
    assert [place["there"]["sent_by"] for place in places if place["there"]] == ["Bea"]
    told = [(e["kind"], e["person"], e["by"]) for e in texts.entries(ada)[:5]]
    assert told == [
        ("text_delivered", None, "program"),
        ("delivery_failed", "Ada", "program"),
        ("delivery_unknown", "Bea", "program"),
        ("text_delivered", "Bea", "program"),
        ("text_delivered", "Ada", "program"),
    ]
    made = json.dumps([fake.posts, fake.emails])
    assert "Ada" not in made and "Bea" not in made  # the names stay here


def test_who_only_writes_or_reads_sends_nothing(
    platform: Platform, client: TestClient, fake: FakeServices
) -> None:
    texts = Texts(platform, client)
    join(platform, "Ada")
    for name, role in (("Cleo", Role.EDITOR), ("Dan", Role.VIEWER)):
        headers = as_member(join(platform, name, role)[1])
        for service in ("buffer", "brevo"):
            answer = texts.send(service, headers)
            assert "approver or an owner can send" in _error(answer, 403, "forbidden")["message"]
        assert client.get(f"{texts.url}/deliveries", headers=headers).json() == []
    assert not platform.connectors.send_next() and fake.asked == []


# --------------------------------------------------------------------------- #
# What a team shares
# --------------------------------------------------------------------------- #
def test_one_member_looks_and_another_one_saves(
    platform: Platform, client: TestClient, google: FakeGoogle
) -> None:
    texts = Texts(platform, client)
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.EDITOR)))
    path = f"{texts.url}/results/sources/ga4"
    seen = client.post(f"{path}/preview", json=DAYS, headers=ada).json()
    body = {**DAYS, "fingerprint": seen["fingerprint"]}
    saved = client.post(f"{path}/imports", json=body, headers=bea)
    assert saved.status_code == 201, saved.text
    assert len(google.questions) == 1  # her colleague had the answer already
    (entry, *_) = texts.entries(ada)
    assert (entry["kind"], entry["person"]) == ("results_imported", "Bea")
    # A stranger with a campaign of the same name does not get the answer that is held.
    eve = as_member(join(platform, "Eve", scope=scope_for(BETA))[1])
    theirs = Texts(platform, client, scope_for(BETA))
    client.post(f"{path}/preview", json=DAYS, headers=ada)
    other = f"{theirs.url}/results/sources/ga4/imports"
    assert client.post(other, json=body, headers=eve).status_code == 201
    assert len(google.questions) == 3
    assert client.get(f"{texts.url}/results", headers=eve).status_code == 404


def test_the_questions_of_a_team_count_together(
    platform: Platform, client: TestClient, google: FakeGoogle
) -> None:
    platform.result_sources._questions = Questions(tenant=2, server=9)
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.EDITOR)))
    here = as_member(platform.sessions.open(HERE)[0])
    path = f"{Texts(platform, client).url}/results/sources/ga4/preview"
    for headers in (ada, bea):
        assert client.post(path, json=DAYS, headers=headers).status_code == 200
    for headers, who in ((ada, "Your team has"), (bea, "Your team has"), (here, "You have")):
        answer = client.post(path, json=DAYS, headers=headers)
        message = _error(answer, 429, "rate_limited")["message"]
        assert message.startswith(f"{who} asked Google Analytics 2 times within an hour")
    assert len(google.questions) == 2
    eve = as_member(join(platform, "Eve", scope=scope_for(BETA))[1])
    theirs = f"{Texts(platform, client, scope_for(BETA)).url}/results/sources/ga4/preview"
    assert client.post(theirs, json=DAYS, headers=eve).status_code == 200


def test_the_websites_of_a_team_count_together(platform: Platform) -> None:
    ada, bea = (join(platform, name)[0].scope for name in ("Ada", "Bea"))
    eve = join(platform, "Eve", scope=scope_for(BETA))[0].scope
    drafts = platform.brand_drafts
    website = drafts._pages
    reached, answer = threading.Semaphore(0), threading.Event()

    class Slow:
        def fetch_text(self, url: str) -> tuple[str, str, str]:
            reached.release()
            assert answer.wait(30)
            raise ToolError("it takes too long to answer.")

    def ask(scope: Scope) -> None:
        with pytest.raises(Exception, match="too long"):
            drafts.start(scope, "https://slow.test/")

    drafts._pages = Slow()
    asking = [threading.Thread(target=ask, args=(who,)) for who in (ada, bea)][:MAX_READING]
    for thread in asking:
        thread.start()
        assert reached.acquire(timeout=30)
    drafts._pages = website
    for scope, whom in ((ada, "your team"), (HERE, "you")):
        with pytest.raises(CapacityError, match=f"being read for {whom} already"):
            drafts.start(scope, "https://nordlys.test/")
    assert drafts.start(eve, "https://nordlys.test/").id
    answer.set()
    for thread in asking:
        thread.join(30)


# --------------------------------------------------------------------------- #
# What a team hears of others on the server
# --------------------------------------------------------------------------- #
def _preview(platform: Platform, scope: Scope, headers: dict[str, str]) -> dict[str, Any]:
    client = TestClient(create_app(platform.settings, platform=platform, links=LoginLinks()))
    path = f"{Texts(platform, client, scope).url}/results/sources/ga4/preview"
    answer = client.post(path, json=DAYS, headers=headers)
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()
    return found


def _names(seen: dict[str, Any]) -> list[str]:
    return [name for group in seen["left_out"] for name in group["names"]]


def test_a_member_hears_of_other_campaigns_only_if_nobody_else_is_here(
    tmp_path: Path, fake: FakeServices, google: FakeGoogle
) -> None:
    """The property is of the whole server. The winter sale can be the campaign of somebody who
    uses it with a key, and only who has the computer may know that."""
    alone = _platform(tmp_path / "alone", fake, google, api_keys="")
    member = as_member(join(alone, "Ada")[1])
    seen = _preview(alone, HERE, member)
    assert (_names(seen), seen["shared"]) == (["winter-sale"], False)
    alone.close()

    beside_a_key = _platform(tmp_path / "keys", fake, google)
    member = as_member(join(beside_a_key, "Ada")[1])
    here = as_member(beside_a_key.sessions.open(HERE)[0])
    seen = _preview(beside_a_key, HERE, member)
    assert (_names(seen), seen["shared"]) == ([], True)
    assert _names(_preview(beside_a_key, HERE, here)) == ["winter-sale"]
    beside_a_key.close()


def test_a_team_whose_key_is_gone_is_still_somebody_else(
    tmp_path: Path, fake: FakeServices, google: FakeGoogle
) -> None:
    platform = _platform(tmp_path, fake, google)
    join(platform, "Eve", scope=scope_for(BETA))
    platform.close()
    later = _platform(tmp_path, fake, google, api_keys="")
    seen = _preview(later, HERE, as_member(join(later, "Ada")[1]))
    assert (_names(seen), seen["shared"]) == ([], True)
    eve = as_member(later.members.sign_in("eve@example.com", PASSWORD)[0])
    seen = _preview(later, scope_for(BETA), eve)
    assert (_names(seen), seen["shared"]) == ([], True)
    later.close()
