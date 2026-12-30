"""Results from Google Analytics over HTTP, with a stand-in for Google."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.services import Platform
from campaign_forge.services.results_sources import Questions, Quota
from campaign_forge.tools.google_analytics import GoogleAnalytics
from tests import campaign_data
from tests.fake_google import (
    DISABLED,
    EMAIL,
    NOW,
    PROPERTY,
    FakeGoogle,
    Pauses,
    account,
    refusal,
)

ALPHA = "key-alpha-0123456789"
BETA = "key-beta-0123456789"
A = {"X-API-Key": ALPHA}
B = {"X-API-Key": BETA}
#: Long ago, so that the day of the test does not matter.
DAYS = {"first_day": "2025-12-01", "last_day": "2025-12-20"}


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle(
        [
            ("2025-12-02", "summer-sale", "ads-1-v1", 40, 3),
            ("2025-12-03", "summer-sale", "banner", 6, 0),
        ]
    )


@pytest.fixture
def platform(tmp_path: Path, google: FakeGoogle) -> Iterator[Platform]:
    client = GoogleAnalytics(
        PROPERTY, account, transport=google.transport, clock=lambda: NOW, sleep=Pauses().sleep
    )
    built = campaign_data.platform(
        tmp_path, google_analytics=client, api_keys=f"{ALPHA},{BETA}", api_rate_limit=1000
    )
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as opened:
        yield opened


@pytest.fixture
def results(platform: Platform) -> str:
    campaign = campaign_data.campaign(platform, scope=scope_for(ALPHA))
    return f"/api/v2/campaigns/{campaign}/results"


def _error(response: Any, status: int, kind: str) -> str:
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["type"] == kind
    return str(error["message"])


def test_look_and_save(client: TestClient, results: str) -> None:
    assert client.get("/api/v2/results/sources", headers=A).json() == [
        {"id": "ga4", "name": "Google Analytics", "counts": "visits", "problem": None}
    ]
    seen = client.post(f"{results}/sources/ga4/preview", json=DAYS, headers=A).json()
    assert (seen["counts"], seen["rows"]) == ("visits", 1)
    assert (seen["total"]["visits"], seen["total"]["clicks"]) == (40, None)
    assert seen["texts"][0]["tag"] == "ads-1-v1"
    assert seen["left_out"] == [{"reason": "unknown_text", "visits": 6, "names": ["banner"]}]
    assert (seen["time_zone"], seen["link_names"], seen["limits"]) == (
        "Etc/UTC",
        ["summer-sale"],
        [],
    )
    body = {**DAYS, "fingerprint": seen["fingerprint"]}
    saved = client.post(f"{results}/sources/ga4/imports", json=body, headers=A)
    assert saved.status_code == 201
    (entry,) = saved.json()["imports"]
    assert (entry["source"], entry["name"], entry["last_day"]) == (
        "ga4",
        "Google Analytics",
        "2025-12-20",
    )
    assert saved.json()["channels"][0]["key_events_per_visit"] == 0.075
    again = client.post(f"{results}/sources/ga4/imports", json=body, headers=A)
    assert "here already" in _error(again, 409, "conflict")
    left = client.delete(f"{results}/imports/{entry['id']}", headers=A).json()
    assert (left["imports"], left["channels"]) == ([], [])


@pytest.mark.parametrize(
    "body",
    [
        {"first_day": DAYS["first_day"]},
        {"link_names": ["summer-sale"]},
        {**DAYS, "last_day": "soon"},
        {**DAYS, "link_names": [" "]},
        {**DAYS, "link_names": ["summer-sale", "???"]},
        {**DAYS, "link_names": ["a"] * 11},
        {**DAYS, "property": "1"},
    ],
)
def test_a_question_that_makes_no_sense(
    client: TestClient, results: str, google: FakeGoogle, body: Any
) -> None:
    answer = client.post(f"{results}/sources/ga4/preview", json=body, headers=A)
    _error(answer, 422, "invalid_request")
    assert google.hosts == set()


def test_a_service_that_counts_visits_needs_days(
    client: TestClient, results: str, google: FakeGoogle
) -> None:
    for path, more in (("preview", {}), ("imports", {"fingerprint": "f" * 64})):
        answer = client.post(f"{results}/sources/ga4/{path}", json=more, headers=A)
        assert "for which days to ask Google Analytics" in _error(answer, 400, "bad_request")
    assert google.hosts == set()


def test_two_tenants_with_one_campaign_name_hear_that_visits_can_mix(
    client: TestClient, platform: Platform, results: str
) -> None:
    """Google has one name for the links of both, so each gets the visits of both."""
    theirs = campaign_data.campaign(platform, scope=scope_for(BETA))
    for headers, path in ((A, results), (B, f"/api/v2/campaigns/{theirs}/results")):
        seen = client.post(f"{path}/sources/ga4/preview", json=DAYS, headers=headers).json()
        assert (seen["total"]["visits"], seen["shared"]) == (40, True)
        assert seen["namesakes"] == []  # nobody hears which other campaigns there are


def test_no_answer_says_why_and_saves_nothing(
    client: TestClient, results: str, google: FakeGoogle, caplog: pytest.LogCaptureFixture
) -> None:
    preview = f"{results}/sources/ga4/preview"
    google.instead.append((403, DISABLED))
    with caplog.at_level(logging.WARNING):
        message = _error(client.post(preview, json=DAYS, headers=A), 502, "source_failed")
    assert "Data API is not enabled" in message
    # The log of the server says the same, and nobody learns the account or the key.
    assert "Google Analytics gave no results: The Google Analytics Data API" in caplog.text
    google.instead.append(refusal(429, "Exhausted by 203.0.113.7.", "RESOURCE_EXHAUSTED"))
    with caplog.at_level(logging.DEBUG):
        message = _error(client.post(preview, json=DAYS, headers=A), 502, "source_failed")
    assert message.endswith("is used up for now. Google says: Exhausted by [address].")
    # The words of Google are for the person who asked. The log has the reason without them.
    assert "gave no results: The free quota of this Google Analytics property" in caplog.text
    assert "Exhausted" not in caplog.text
    google.instead.extend([httpx.ReadTimeout("slow")] * 3)
    assert "20 seconds" in _error(client.post(preview, json=DAYS, headers=A), 502, "source_failed")
    google.instead.append((200, b"<html>"))
    assert "cannot be read" in _error(
        client.post(preview, json=DAYS, headers=A), 502, "source_failed"
    )
    assert EMAIL not in caplog.text
    assert client.get(results, headers=A).json()["imports"] == []


def test_too_many_questions_are_refused_with_the_time_to_wait(
    client: TestClient, platform: Platform, results: str, google: FakeGoogle
) -> None:
    questions = Questions("Google Analytics", Quota(tenant=1, server=9))
    platform.result_sources._questions["ga4"] = questions
    preview = f"{results}/sources/ga4/preview"
    assert client.post(preview, json=DAYS, headers=A).status_code == 200
    body = {**DAYS, "fingerprint": "f" * 64}
    for path, sent in ((preview, DAYS), (f"{results}/sources/ga4/imports", body)):
        answer = client.post(path, json=sent, headers=A)
        assert "Ask again in 60 minutes" in _error(answer, 429, "rate_limited")
        assert 3590 < int(answer.headers["retry-after"]) <= 3600
    assert len(google.questions) == 1


def test_an_answer_that_was_never_shown_is_not_saved(client: TestClient, results: str) -> None:
    body = {**DAYS, "fingerprint": "f" * 64}
    answer = client.post(f"{results}/sources/ga4/imports", json=body, headers=A)
    assert "Nothing was saved" in _error(answer, 409, "conflict")


def test_another_tenant_and_another_service(
    client: TestClient, results: str, google: FakeGoogle
) -> None:
    def refused(headers: dict[str, str], service: str, path: str, sent: dict[str, str]) -> str:
        answer = client.post(f"{results}/sources/{service}/{path}", json=sent, headers=headers)
        return _error(answer, 404, "not_found")

    for path, more in (("preview", {}), ("imports", {"fingerprint": "f" * 64})):
        sent = {**DAYS, **more}
        # The campaign is looked for first: a stranger does not learn what else is wrong.
        for service, days in (("ga4", {}), ("ads", {}), ("ga4", {"first_day": "2025-12-31"})):
            assert refused(B, service, path, {**sent, **days}).startswith("Campaign ")
        assert refused(A, "ads", path, sent).startswith("No service 'ads'")
        assert client.post(f"{results}/sources/ga4/{path}", json=sent).status_code == 401
    assert client.get("/api/v2/results/sources").status_code == 401
    assert google.hosts == set()


def test_a_problem_with_the_settings_is_shown_and_not_the_path(tmp_path: Path) -> None:
    platform = campaign_data.platform(
        tmp_path, api_keys=ALPHA, ga4_property_id="123", ga4_key_file=str(tmp_path / "secret.json")
    )
    campaign = campaign_data.campaign(platform, scope=scope_for(ALPHA))
    with TestClient(create_app(platform.settings, platform=platform)) as client:
        (source,) = client.get("/api/v2/results/sources", headers=A).json()
        assert source["problem"] == "The file in CF_GA4_KEY_FILE cannot be read. Is the path right?"
        path = f"/api/v2/campaigns/{campaign}/results/sources/ga4/preview"
        assert "secret" not in _error(client.post(path, json=DAYS, headers=A), 400, "bad_request")
        assert "secret" not in client.get("/api/v2/settings", headers=A).text
