"""Results, links, the calendar and the exports over HTTP."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.config import Settings
from campaign_forge.services import Platform
from tests import campaign_data

ALPHA = "key-alpha-0123456789"
BETA = "key-beta-0123456789"
A = {"X-API-Key": ALPHA}
CSV = {**A, "Content-Type": "text/csv"}
FILE = (
    "Day,Channel,utm_content,Impressions,Clicks\n"
    "2026-12-31,Facebook,ads-1-v1,1000,20\n"
    "2027-01-01,Facebook,ads-2-v1,1000,30\n"
    "2027-01-01,Email,,,5\n"
    "soon,Email,,,5\n"
)


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
            api_keys=f"{ALPHA},{BETA}",
            api_rate_limit=1000,
            api_max_body_bytes=20_000,
        )
    )
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as opened:
        yield opened


@pytest.fixture
def url(platform: Platform) -> str:
    campaign = campaign_data.campaign(platform, scope=scope_for(ALPHA))
    return f"/api/v2/campaigns/{campaign}"


def _error(response: Any, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error: dict[str, Any] = response.json()["error"]
    assert error["type"] == kind
    return error


def test_from_a_file_to_results_and_back(client: TestClient, url: str) -> None:
    results = f"{url}/results"
    empty = client.get(results, headers=A).json()
    assert (empty["imports"], empty["channels"], empty["total"]) == ([], [], None)
    seen = client.post(f"{results}/preview", content=FILE, headers=CSV).json()
    assert {c["field"]: c["header"] for c in seen["columns"]}["tag"] == "utm_content"
    assert (seen["rows"], seen["matched"], seen["skipped"]) == (3, 2, 1)
    assert seen["skipped_rows"][0]["line"] == 5
    assert seen["missing"] == ["conversions", "spend", "revenue"]
    assert client.get(results, headers=A).json() == empty

    saved = client.post(
        f"{results}/imports", params={"name": "week 1.csv"}, content=FILE, headers=CSV
    )
    assert saved.status_code == 201
    body = saved.json()
    (entry,) = body["imports"]
    assert (entry["name"], entry["rows"], entry["skipped"]) == ("week 1.csv", 3, 1)
    assert (entry["first_day"], entry["last_day"]) == ("2026-12-31", "2027-01-01")
    assert [(c["name"], c["clicks"], c["ctr"]) for c in body["channels"]] == [
        ("Email", 5, None),
        ("Facebook", 50, 0.025),
    ]
    # One channel has no impressions, so the campaign has no number of them, and no rate.
    assert (body["total"]["clicks"], body["total"]["impressions"]) == (55, None)
    assert body["total"]["ctr"] is None
    assert [t["tag"] for t in body["texts"]] == ["ads-1-v1", "ads-2-v1"]
    again = client.post(f"{results}/imports", content=FILE, headers=CSV)
    assert "here already: week 1.csv" in _error(again, 409, "conflict")["message"]

    compared = client.get(
        f"{results}/compare", params={"first": "ads-1-v1", "second": "ads-2-v1"}, headers=A
    ).json()
    assert (compared["state"], compared["first"]["hits"], compared["first"]["base"]) == (
        *("not_enough", 20, 1000),
    )
    assert compared["needed"] > 10_000 and compared["p_value"] is None

    deleted = client.delete(f"{results}/imports/{entry['id']}", headers=A)
    assert deleted.json() == empty
    _error(client.delete(f"{results}/imports/{entry['id']}", headers=A), 404, "not_found")


def test_a_date_that_can_mean_two_days_is_asked_about(client: TestClient, url: str) -> None:
    file = "Day,Channel,Clicks\n03/04/2026,Email,5\n"
    preview = f"{url}/results/preview"
    error = _error(client.post(preview, content=file, headers=CSV), 422, "ambiguous_dates")
    assert error["details"] == ["03/04/2026"]
    answer = client.post(preview, params={"day_first": True}, content=file, headers=CSV)
    assert answer.json()["first_day"] == "2026-04-03"


@pytest.mark.parametrize(
    ("content", "problem"),
    [(b"", "no data rows"), (b"PK\x03\x04", "Excel"), (b"Name\nx\n", "date")],
)
def test_a_file_that_cannot_be_read_says_why(
    client: TestClient, url: str, content: bytes, problem: str
) -> None:
    answer = client.post(f"{url}/results/imports", content=content, headers=CSV)
    assert problem in _error(answer, 422, "unreadable_file")["message"]


def test_a_file_over_the_limit_of_the_api_is_not_read(client: TestClient, url: str) -> None:
    file = FILE + "2026-12-31,Email,,,1\n" * 2000
    answer = client.post(f"{url}/results/preview", content=file, headers=CSV)
    assert answer.status_code == 413


def test_targets_are_set_and_removed(client: TestClient, url: str) -> None:
    client.post(f"{url}/results/imports", content=FILE, headers=CSV)
    target = f"{url}/results/targets"
    body = client.put(f"{target}/clicks", json={"value": 60}, headers=A).json()
    assert body["targets"] == [
        {
            **{"metric": "clicks", "target": 60, "at_most": False},
            **{"measured": 55, "state": "not_met", "known": None, "missing": []},
        }
    ]
    for value in (0, -1, 1e13, "many", None):
        answer = client.put(f"{target}/clicks", json={"value": value}, headers=A)
        _error(answer, 422, "invalid_request")
    _error(client.put(f"{target}/ctr", json={"value": 2.5}, headers=A), 400, "bad_request")
    _error(client.put(f"{target}/fame", json={"value": 1}, headers=A), 422, "invalid_request")
    assert client.delete(f"{target}/clicks", headers=A).json()["targets"] == []


def test_a_target_says_which_channel_has_no_spend(client: TestClient, url: str) -> None:
    file = "Day,Channel,Clicks,Spend\n2026-12-30,Ads,9,950\n2026-12-31,Ads,1,1\n"
    client.post(f"{url}/results/imports", content=f"{file}2026-12-31,News,7,\n", headers=CSV)
    body = client.put(f"{url}/results/targets/spend", json={"value": 900}, headers=A).json()
    (target,) = body["targets"]
    assert (target["state"], target["measured"]) == ("not_met", None)
    assert (target["known"], target["missing"]) == (951, ["News"])
    assert [(day["name"], day["channels"]) for day in body["days"]] == [
        ("2026-12-30", 1),
        ("2026-12-31", 2),
    ]


def test_links_appear_with_the_landing_page(client: TestClient, url: str) -> None:
    assert client.get(f"{url}/links", headers=A).json() == {"landing_url": "", "links": []}
    page = f"{url}/landing-page"
    body = client.put(page, json={"url": "https://example.com/shop"}, headers=A).json()
    assert len(body["links"]) == 8
    first = body["links"][0]
    assert (first["tag"], first["kind"], first["title"]) == ("ads-1-v1", "ad", "Ads")
    assert first["url"].startswith("https://example.com/shop?utm_source=facebook&")
    _error(client.put(page, json={"url": "javascript:x"}, headers=A), 422, "invalid_address")
    assert client.put(page, json={"url": ""}, headers=A).json()["links"] == []


def test_the_calendar_lists_posts_and_emails_by_day(client: TestClient, url: str) -> None:
    body = client.get(f"{url}/calendar", headers=A).json()
    assert body["start"] is None
    assert [(e["day"], e["date"], e["kind"]) for e in body["entries"]][:3] == [
        *((1, None, "post"), (1, None, "email"), (4, None, "post")),
    ]
    ids = {c["id"] for c in client.get(url, headers=A).json()["content"]}
    assert {e["content_id"] for e in body["entries"]} < ids


def test_files_are_downloads_that_a_browser_does_not_open(client: TestClient, url: str) -> None:
    for file, media in (
        ("ads.csv", "text/csv; charset=utf-8"),
        ("social-calendar.csv", "text/csv; charset=utf-8"),
        ("emails.zip", "application/zip"),
    ):
        answer = client.get(f"{url}/exports/{file}", headers=A)
        assert answer.status_code == 200
        assert answer.headers["content-type"] == media
        assert answer.headers["x-content-type-options"] == "nosniff"
        name = f'attachment; filename="summer-sale-{file}"'
        assert answer.headers["content-disposition"] == name
    assert zipfile.is_zipfile(io.BytesIO(answer.content))
    error = _error(client.get(f"{url}/exports/calendar.ics", headers=A), 409, "conflict")
    assert "start date" in error["message"]
    _error(client.get(f"{url}/exports/users.csv", headers=A), 422, "invalid_request")
