"""The totals of posts and emails over HTTP, with stand-ins for Buffer and Brevo (ADR-075)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.domain.delivery import Destination
from campaign_forge.services import Platform
from campaign_forge.services.results_sources import Questions, Quota
from tests import campaign_data
from tests.fake_services import (
    BREVO_KEY,
    BUFFER_KEY,
    FakeServices,
    Trouble,
    fake_services,
)
from tests.test_connectors import _until

ALPHA = "key-alpha-0123456789"
BETA = "key-beta-0123456789"
A = {"X-API-Key": ALPHA}
B = {"X-API-Key": BETA}
OUT = "2026-12-03T09:00:00.000Z"
FILE = b"Day,Channel,Impressions,Clicks,Spend\n2026-12-03,LinkedIn,10000,100,50\n"


@pytest.fixture
def fake() -> Iterator[FakeServices]:
    with fake_services() as services:
        yield services


@pytest.fixture
def platform(tmp_path: Path, fake: FakeServices) -> Iterator[Platform]:
    built = campaign_data.platform(
        tmp_path, clients=fake.clients(), api_keys=f"{ALPHA},{BETA}", api_rate_limit=1000
    )
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as opened:
        yield opened


@pytest.fixture
def campaign(platform: Platform, fake: FakeServices) -> str:
    """Two posts of it are in Buffer and one email in Brevo. One post and the email are out."""
    scope = scope_for(ALPHA)
    campaign = campaign_data.campaign(platform, scope=scope)
    social, email = (
        campaign_data.item_id(platform, campaign, name, scope) for name in ("social", "email")
    )
    for item in (social, email):
        platform.launch.approve(scope, campaign, item, version=1)
    for part in (1, 2):
        platform.connectors.send_post(scope, campaign, social, 1, part, channel_id="li")
        assert platform.connectors.send_next()
    platform.connectors.send_email(scope, campaign, email, 1, 1, sender_id=7)
    assert platform.connectors.send_next()
    fake.post_is_out("post-1", OUT, impressions=500, clicks=10)
    fake.email_is_out(11, OUT, sent=120, clickers=12)
    fake.asked.clear()
    return campaign


@pytest.fixture
def results(campaign: str) -> str:
    return f"/api/v2/campaigns/{campaign}/results"


def _error(response: Any, status: int, kind: str) -> str:
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["type"] == kind
    return str(error["message"])


def test_look_and_save(
    client: TestClient, platform: Platform, campaign: str, results: str, fake: FakeServices
) -> None:
    assert client.get("/api/v2/results/sources", headers=A).json() == [
        {"id": "buffer", "name": "Buffer", "counts": "totals", "problem": None},
        {"id": "brevo", "name": "Brevo", "counts": "totals", "problem": None},
    ]
    assert fake.asked == []  # nothing is asked before a person does it
    seen = client.post(f"{results}/sources/buffer/preview", json={}, headers=A).json()
    social = campaign_data.item_id(platform, campaign, "social", scope_for(ALPHA))
    post = {
        "tag": "social-1-v1",
        "content_id": social,
        "version": 1,
        "number": 1,
        "kind": "post",
        "label": "First day",
        "channel": "LinkedIn",  # where it went, although it was written for Instagram
        "account": "EcoSip on LinkedIn",
    }
    assert seen == {
        "counts": "totals",
        "rows": 1,
        "counted": [{**post, "day": "2026-12-03", "impressions": 500, "clicks": 10}],
        "left_out": [
            {
                **post,
                "tag": "social-2-v1",
                "number": 2,
                "label": "Fourth day",
                "reason": "not_out",
                "state": "draft",
                "stays": False,
            }
        ],
        "more": 0,
        "replaced": 0,
        "same_as": None,
        "dropped": [],
        "overlaps": [],
        "file_channels": [],
        "incomplete": [],
        "fingerprint": seen["fingerprint"],
    }
    body = {"fingerprint": seen["fingerprint"]}
    saved = client.post(f"{results}/sources/buffer/imports", json=body, headers=A)
    assert saved.status_code == 201
    (entry,) = saved.json()["imports"]
    assert (entry["source"], entry["name"], entry["first_day"]) == (
        "buffer",
        "Buffer",
        "2026-12-03",
    )
    (channel,) = saved.json()["channels"]
    assert (channel["name"], channel["impressions"], channel["clicks"], channel["ctr"]) == (
        "LinkedIn",
        500,
        10,
        0.02,
    )
    again = client.post(f"{results}/sources/buffer/imports", json=body, headers=A)
    assert "here already" in _error(again, 409, "conflict")
    assert len(fake.asked) == 2  # to look, and because the held answer was used up


def test_a_file_and_a_service_for_one_channel_are_named_everywhere(
    client: TestClient, results: str
) -> None:
    buffer = f"{results}/sources/buffer"
    file = client.post(f"{results}/preview", content=FILE, headers=A).json()
    assert file["overlaps"] == []
    client.post(f"{results}/imports", params={"name": "ads.csv"}, content=FILE, headers=A)
    seen = client.post(f"{buffer}/preview", json={}, headers=A).json()
    both = {
        "source": "buffer",
        "service": "Buffer",
        "channel": "LinkedIn",
        "in_file": "LinkedIn",
        "tags": [],
    }
    assert seen["overlaps"] == [both]
    assert (seen["file_channels"], seen["incomplete"]) == (["LinkedIn"], ["spend", "cpc"])
    assert client.get(results, headers=A).json()["overlaps"] == []
    body = {"fingerprint": seen["fingerprint"]}
    assert client.post(f"{buffer}/imports", json=body, headers=A).json()["overlaps"] == [both]
    assert client.get(results, headers=A).json()["overlaps"] == [both]
    file = client.post(f"{results}/preview", content=FILE, headers=A).json()
    assert file["overlaps"] == [both]


def test_an_email_and_a_number_that_goes(
    client: TestClient, platform: Platform, campaign: str, results: str, fake: FakeServices
) -> None:
    brevo = f"{results}/sources/brevo"
    seen = client.post(f"{brevo}/preview", json={}, headers=A).json()
    (email,) = seen["counted"]
    assert (email["channel"], email["account"]) == ("Email", "EcoSip <hello@ecosip.example>")
    assert (email["kind"], email["impressions"], email["clicks"]) == ("email", None, 12)
    client.post(f"{brevo}/imports", json={"fingerprint": seen["fingerprint"]}, headers=A)
    # A second one of the same text goes out, and somebody deletes the first.
    scope = scope_for(ALPHA)
    item = campaign_data.item_id(platform, campaign, "email", scope)
    first = platform.connectors.sent(scope, campaign)
    after = next(delivery.id for delivery in first if delivery.item_id == item)
    platform.connectors.send_email(scope, campaign, item, 1, 1, sender_id=7, after=after)
    _until(lambda: len(platform._deliveries.made(scope, campaign, Destination.BREVO)) == 2)
    fake.emails.pop(0)
    fake.email_is_out(12, "2026-12-05T09:00:00.000Z", sent=9, clickers=1)
    seen = client.post(f"{brevo}/preview", json={}, headers=A).json()
    assert [(part["reason"], part["stays"]) for part in seen["left_out"]] == [("gone", False)]
    assert seen["dropped"] == [
        {"tag": "email-1-v1", "label": "Letter 1", "channel": "Email", "day": "2026-12-03"}
    ]


@pytest.mark.parametrize(
    ("body", "status", "kind"),
    [
        ({"first_day": "2026-12-01", "last_day": "2026-12-20"}, 400, "bad_request"),
        ({"first_day": "2026-12-01"}, 422, "invalid_request"),
        ({"posts": ["post-1"]}, 422, "invalid_request"),
        ({"remote_id": "post-1"}, 422, "invalid_request"),
    ],
)
def test_nobody_can_say_what_to_ask_for(
    client: TestClient, results: str, fake: FakeServices, body: Any, status: int, kind: str
) -> None:
    answer = client.post(f"{results}/sources/buffer/preview", json=body, headers=A)
    _error(answer, status, kind)
    assert fake.asked == []


def test_another_tenant_and_no_key(client: TestClient, results: str, fake: FakeServices) -> None:
    for service in ("buffer", "brevo"):
        for path, body in (("preview", {}), ("imports", {"fingerprint": "f" * 64})):
            url = f"{results}/sources/{service}/{path}"
            answer = client.post(url, json=body, headers=B)
            assert _error(answer, 404, "not_found").startswith("Campaign ")
            assert client.post(url, json=body).status_code == 401
    assert fake.asked == []


def test_no_answer_and_too_many_requests(
    client: TestClient, platform: Platform, results: str, fake: FakeServices
) -> None:
    fake.asked_trouble.append(Trouble(429, {}, {"Retry-After": "120"}))
    preview = f"{results}/sources/brevo/preview"
    message = _error(client.post(preview, json={}, headers=A), 502, "source_failed")
    assert message == "Brevo takes no more requests at the moment. Ask again in 2 minutes."
    questions = Questions("Buffer", Quota(tenant=2, server=9))
    platform.result_sources._questions["buffer"] = questions
    preview = f"{results}/sources/buffer/preview"
    for _ in range(2):
        assert client.post(preview, json={}, headers=A).status_code == 200
    answer = client.post(preview, json={}, headers=A)
    assert "Buffer got 2 requests from you" in _error(answer, 429, "rate_limited")
    assert 3590 < int(answer.headers["retry-after"]) <= 3600


@pytest.mark.parametrize(("service", "key"), [("buffer", BUFFER_KEY), ("brevo", BREVO_KEY)])
def test_the_words_of_a_service_come_without_the_key_and_an_address(
    client: TestClient,
    results: str,
    fake: FakeServices,
    caplog: pytest.LogCaptureFixture,
    service: str,
    key: str,
) -> None:
    words = {"message": f"{key} is not known at 192.0.2.17"}
    fake.asked_trouble.append(Trouble(401, words))
    answer = client.post(f"{results}/sources/{service}/preview", json={}, headers=A)
    message = _error(answer, 502, "source_failed")
    assert message.endswith(" says: [REDACTED] is not known at [address]")
    assert "gave no results" in caplog.text
    assert "is not known" not in caplog.text and key not in caplog.text


@pytest.mark.parametrize(
    ("keys", "limits"),
    [(None, 1), (ALPHA, 1), (f"{ALPHA},{ALPHA}", 1), (f"{ALPHA},{BETA}", 2)],
)
def test_one_key_has_half_a_day_of_buffer_only_where_several_share_the_server(
    tmp_path: Path, fake: FakeServices, keys: str | None, limits: int
) -> None:
    """Who has a server alone can use all of its requests to Buffer."""
    platform = campaign_data.platform(tmp_path, clients=fake.clients(), api_keys=keys)
    try:
        questions = platform.result_sources._questions
        assert len(questions["buffer"]._tenant) == limits
        assert len(questions["brevo"]._tenant) == 1  # both of its limits are of an hour
    finally:
        platform.close()


def test_a_key_that_cannot_be_one_is_a_problem_of_the_source(tmp_path: Path) -> None:
    platform = campaign_data.platform(tmp_path, api_keys=ALPHA, buffer_api_key="no key\u00e9")
    with TestClient(create_app(platform.settings, platform=platform)) as client:
        (source,) = client.get("/api/v2/results/sources", headers=A).json()
        assert (source["id"], source["problem"]) == (
            "buffer",
            "CF_BUFFER_API_KEY has a character that no key has.",
        )
