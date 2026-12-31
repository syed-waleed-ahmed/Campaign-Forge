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
from campaign_forge.exceptions import CapacityError, ToolError, TooManyQuestionsError
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.brand_draft import MAX_READING
from campaign_forge.services.connectors import Clients
from campaign_forge.services.members import Tenants
from campaign_forge.services.results_sources import Questions, Quota
from campaign_forge.tools.google_analytics import GoogleAnalytics
from tests import campaign_data
from tests.fake_google import PROPERTY, FakeGoogle, account
from tests.fake_services import BREVO_KEY, BUFFER_KEY, FakeServices, Trouble, fake_services
from tests.member_helpers import PASSWORD, as_member, join, quick
from tests.test_api_v2 import ALPHA, BETA, _error, _settings

HERE = Scope.local()
DAYS = {"first_day": "2026-01-01", "last_day": "2026-01-31"}
OUT = "2026-01-05T09:00:00.000Z"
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


@pytest.mark.parametrize(("service", "what"), [("buffer", "Post"), ("brevo", "Email")])
def test_who_sends_it_a_second_time_hears_who_sent_the_first(
    platform: Platform, client: TestClient, fake: FakeServices, service: str, what: str
) -> None:
    """The name is in the row of the delivery, which only its own workspace reads."""
    ours, theirs = Texts(platform, client), Texts(platform, client, scope_for(BETA))
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.APPROVER)))
    eve = as_member(join(platform, "Eve", scope=scope_for(BETA))[1])
    here, key = as_member(platform.sessions.open(HERE)[0]), {"X-API-Key": BETA}
    end = "Nothing was sent a second time."

    def refused(texts: Texts, headers: dict[str, str], part: int = 1) -> str:
        message: str = _error(texts.send(service, headers, part), 409, "conflict")["message"]
        return message

    assert ours.send(service, ada).status_code == 202
    on_its_way = f"{what} 1 of version 1 is on its way there. Ada sent it. {end}"
    assert refused(ours, bea) == on_its_way
    assert platform.connectors.send_next()
    there = f"{what} 1 of version 1 is there already. Ada sent it. {end}"
    assert [refused(ours, who) for who in (bea, ada, here)] == [there] * 3
    fake.trouble.append(Trouble(cut=True))
    ours.send(service, bea, part=2)
    assert platform.connectors.send_next()
    in_doubt = f"{what} 2 of version 1 may be there already. Bea sent it. {end}"
    assert refused(ours, ada, part=2) == in_doubt
    # Who has the computer, and a program with a key, are no members: there is no name.
    assert ours.send(service, here, part=3).status_code == 202
    assert refused(ours, ada, part=3) == f"{what} 3 of version 1 is on its way there. {end}"
    assert theirs.send(service, key).status_code == 202
    assert refused(theirs, eve) == f"{what} 1 of version 1 is on its way there. {end}"
    # Somebody of another workspace does not get as far as the delivery.
    for stranger in (eve, key):
        answer = ours.send(service, stranger)
        assert answer.status_code == 404 and "Ada" not in answer.text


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
    questions = Questions("Google Analytics", Quota(tenant=2, server=9))
    platform.result_sources._questions["ga4"] = questions
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.EDITOR)))
    here = as_member(platform.sessions.open(HERE)[0])
    path = f"{Texts(platform, client).url}/results/sources/ga4/preview"
    for headers in (ada, bea):
        assert client.post(path, json=DAYS, headers=headers).status_code == 200
    for headers, who in ((ada, "your team"), (bea, "your team"), (here, "you")):
        answer = client.post(path, json=DAYS, headers=headers)
        message = _error(answer, 429, "rate_limited")["message"]
        assert message.startswith(f"Google Analytics got 2 requests from {who} within an hour")
    assert len(google.questions) == 2
    eve = as_member(join(platform, "Eve", scope=scope_for(BETA))[1])
    theirs = f"{Texts(platform, client, scope_for(BETA)).url}/results/sources/ga4/preview"
    assert client.post(theirs, json=DAYS, headers=eve).status_code == 200


def test_a_member_hears_how_many_requests_the_team_has_left(
    platform: Platform, client: TestClient
) -> None:
    platform.result_sources._questions["brevo"] = Questions("Brevo", Quota(tenant=3, server=9))
    texts, ada = Texts(platform, client), as_member(join(platform, "Ada")[1])
    for part in (1, 2):
        texts.send("brevo", ada, part)
        assert platform.connectors.send_next()
    path = f"{texts.url}/results/sources/brevo/preview"
    assert client.post(path, json={}, headers=ada).status_code == 200  # a request for each email
    message = _error(client.post(path, json={}, headers=ada), 429, "rate_limited")["message"]
    assert message.startswith(
        "This takes 2 requests to Brevo, and your team has 1 left within an hour. Ask again in "
    )


def test_a_member_gets_the_numbers_of_what_the_team_sent(
    platform: Platform, client: TestClient, fake: FakeServices
) -> None:
    """Whoever of the team sent it. All teams here use the same accounts, and none of them sees
    the numbers of another."""
    ours, theirs = Texts(platform, client), Texts(platform, client, scope_for(BETA))
    ada, bea = (as_member(join(platform, *who)[1]) for who in (("Ada",), ("Bea", Role.EDITOR)))
    dan = as_member(join(platform, "Dan", Role.VIEWER)[1])
    eve = as_member(join(platform, "Eve", scope=scope_for(BETA))[1])
    for texts, sender in ((ours, ada), (theirs, eve)):
        for service in ("buffer", "brevo"):
            texts.send(service, sender)
            assert platform.connectors.send_next()
    fake.post_is_out("post-1", OUT, impressions=500, clicks=10)
    fake.post_is_out("post-2", OUT, impressions=900, clicks=90)
    fake.email_is_out(11, OUT, sent=100, clickers=12)
    fake.email_is_out(12, OUT, sent=100, clickers=34)

    def numbers(texts: Texts, service: str, headers: dict[str, str]) -> list[Any]:
        path = f"{texts.url}/results/sources/{service}"
        seen = client.post(f"{path}/preview", json={}, headers=headers).json()
        assert (seen["left_out"], seen["more"]) == ([], 0)
        body = {"fingerprint": seen["fingerprint"]}
        assert client.post(f"{path}/imports", json=body, headers=headers).status_code == 201
        return [(row["tag"], row["impressions"], row["clicks"]) for row in seen["counted"]]

    assert numbers(ours, "buffer", bea) == [("social-1-v1", 500, 10)]
    assert numbers(ours, "brevo", bea) == [("email-1-v1", None, 12)]
    assert numbers(theirs, "buffer", eve) == [("social-1-v1", 900, 90)]
    assert numbers(theirs, "brevo", eve) == [("email-1-v1", None, 34)]
    told = [(entry["kind"], entry["person"]) for entry in ours.entries(dan)[:2]]
    assert told == [("results_imported", "Bea")] * 2
    for service in ("buffer", "brevo"):
        path = f"{ours.url}/results/sources/{service}/preview"
        _error(client.post(path, json={}, headers=dan), 403, "forbidden")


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
# Who has the server alone
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("keys", "teams", "alone"),
    [
        ("", (), True),
        (ALPHA, (), True),  # a single key is of the user of this computer
        (f"{ALPHA},{BETA}", (), False),
        ("", (HERE,), True),
        (BETA, (scope_for(BETA),), True),  # a program and a team on the same campaigns
        (BETA, (HERE,), False),
        ("", (HERE, scope_for(BETA)), False),  # its key is gone, but the team can sign in
    ],
)
def test_one_rule_says_who_has_a_server_alone(
    tmp_path: Path, keys: str, teams: tuple[Scope, ...], alone: bool
) -> None:
    """It decides who sees the address of the server in the words of a service, and who may use
    all of its requests of a day. A team can begin while the server runs."""
    services = {"buffer_api_key": BUFFER_KEY, "brevo_api_key": BREVO_KEY}
    platform = quick(Platform(_settings(tmp_path, api_keys=keys, **services)))
    for number, scope in enumerate(teams):
        join(platform, f"Owner{number}", scope=scope)
    clients = (platform.connectors._buffer, platform.connectors._brevo)
    assert [client and client._service.shows_addresses() for client in clients] == [alone] * 2
    questions = platform.result_sources._questions
    assert {name: asked._alone() for name, asked in questions.items()} == {
        "buffer": alone,
        "brevo": alone,
    }
    platform.close()


@pytest.fixture
def lone_server(tmp_path: Path, fake: FakeServices) -> Iterator[Platform]:
    """A server without a key. Its services ask the rule above who has it alone, as they do with
    real keys."""
    here: list[Platform] = []

    def alone() -> bool:
        (platform,) = here  # it has no key, so its teams are all who can have it
        return Tenants((), platform.members).alone()

    clients = Clients(fake.buffer(shows_addresses=alone), fake.brevo(shows_addresses=alone))
    here.append(quick(Platform(_settings(tmp_path, api_keys=""), clients=clients)))
    yield here[0]
    here[0].close()


@pytest.mark.parametrize(("service", "other"), [("buffer", "brevo"), ("brevo", "buffer")])
def test_what_is_stored_of_the_words_of_a_service_has_no_address_for_later(
    lone_server: Platform, fake: FakeServices, service: str, other: str
) -> None:
    """A team that has the server alone reads its address in an answer of a service. What the
    sender in the background hears is stored and read later, when another team may be here."""
    platform = lone_server
    client = TestClient(create_app(platform.settings, platform=platform, links=LoginLinks()))
    texts, ada = Texts(platform, client), as_member(join(platform, "Ada")[1])
    refusal = Trouble(403, {"message": "192.0.2.17 is new here."})

    def asked(headers: dict[str, str]) -> str:
        """The words for somebody who asks now. An answer that failed is not kept."""
        fake.asked_trouble.append(refusal)
        answer = client.get(texts.address(other), params={"version": 1}, headers=headers)
        message: str = _error(answer, 502, "service_error")["message"]
        return message

    assert asked(ada).endswith("says: 192.0.2.17 is new here.")
    assert texts.send(service, ada).status_code == 202
    fake.trouble.append(refusal)
    assert platform.connectors.send_next()

    join(platform, "Eve", scope=scope_for(BETA))  # another team begins on this server
    bea = as_member(join(platform, "Bea", Role.VIEWER)[1])
    assert asked(bea).endswith("says: [address] is new here.")
    (failed,) = client.get("/api/v2/deliveries", headers=bea).json()["items"]
    assert failed["status"] == "failed"
    assert failed["error"].endswith("says: [address] is new here.")
    offer = client.get(texts.address(service), params={"version": 1}, headers=bea).json()
    stand = client.get(f"{texts.url}/deliveries", headers=bea).json()
    read = json.dumps([failed, offer, stand, texts.entries(bea)])
    assert "192.0.2.17" not in read and read.count("says: [address] is new here.") == 4


def test_what_was_asked_before_the_others_came_counts_too() -> None:
    """Who has a server alone can use the whole day of Buffer. When there are others, half of it
    is left for them, whatever happened before."""
    now, others = [0.0], [False]
    quota = Quota(tenant=4, server=12, server_s=86_400, tenant_long=6)
    questions = Questions("Buffer", quota, alone=lambda: not others[0], clock=lambda: now[0])
    for _ in range(2):
        for _ in range(4):
            questions.count(HERE)
        now[0] += 3600
    others[0] = True
    with pytest.raises(TooManyQuestionsError, match="6 requests from you within 24 hours"):
        questions.count(HERE)
    for _ in range(4):
        questions.count(scope_for(BETA))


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
