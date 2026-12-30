"""``/api/v2``: the sources of a campaign."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.domain.campaign_sources import MAX_TITLE_CHARS
from campaign_forge.domain.sources import MAX_SOURCE_CHARS, MAX_SOURCES
from campaign_forge.services import Platform

from .test_api_v2 import (
    ALPHA,
    BRIEF,
    SOURCE,
    A,
    B,
    _client,
    _create,
    _error,
    _settings,
    client,
    platform,
)

__all__ = ["client", "platform"]


@pytest.fixture
def url(client: TestClient) -> str:
    campaign = _create(client, workflow="full-campaign", brief=BRIEF)
    return f"/api/v2/campaigns/{campaign['id']}"


def _sent(client: TestClient, method: str, url: str, **options: Any) -> dict[str, Any]:
    answer = client.request(method, url, headers=A, **options)
    assert answer.status_code in (200, 201), answer.text
    return dict(answer.json())


def test_a_source_is_added_changed_and_removed(client: TestClient, url: str) -> None:
    empty = _sent(client, "GET", f"{url}/sources")
    assert empty == {
        "campaign_revision": 1,
        "sources": [],
        "max_sources": MAX_SOURCES,
        "read_by": ["Audience research", "Market research"],
        "read_limit": 6000,
        "read_url_limit": 200,
    }
    full = {**SOURCE, "url": "https://example.org/a", "dated": "2026-05-03"}
    added = _sent(client, "POST", f"{url}/sources", json=full)
    (source,) = added["sources"]
    size = len(SOURCE["text"])
    assert {name: source[name] for name in full} == full
    assert (source["revision"], source["characters"], source["read_characters"]) == (1, size, size)
    # The campaign has another revision, and says the same one.
    assert added["campaign_revision"] == 2 == _sent(client, "GET", url)["revision"]

    path = f"{url}/sources/{source['id']}"
    changed = {**SOURCE, "text": "x" * 9000, "revision": 1}
    (source,) = _sent(client, "PUT", path, json=changed)["sources"]
    assert (source["url"], source["dated"], source["revision"]) == ("", None, 2)
    # The line that names it in a request takes its room from the text.
    assert (source["characters"], source["read_characters"]) == (
        9000,
        6000 - len("Survey - user:Survey"),
    )
    message = _error(client.put(path, json=changed, headers=A), 409, "conflict")["message"]
    assert "'Survey' was changed after you opened it" in message
    _error(client.delete(path, params={"revision": 1}, headers=A), 409, "conflict")
    removed = _sent(client, "DELETE", path, params={"revision": 2})
    assert (removed["sources"], removed["campaign_revision"]) == ([], 4)
    _error(client.delete(path, params={"revision": 2}, headers=A), 404, "not_found")

    log = _sent(client, "GET", f"{url}/activity")["entries"]
    assert [entry["kind"] for entry in log[:3]] == [
        "source_removed",
        "source_changed",
        "source_added",
    ]
    assert {entry["note"] for entry in log[:3]} == {"Survey"}


def test_what_is_too_long_is_refused_and_not_cut(client: TestClient, url: str) -> None:
    for wrong in (
        {"text": "x" * (MAX_SOURCE_CHARS + 1)},
        {"title": "x" * (MAX_TITLE_CHARS + 1)},
        {"text": " "},
        {"dated": "yesterday"},
        {"content": "no such field"},
    ):
        answer = client.post(f"{url}/sources", json={**SOURCE, **wrong}, headers=A)
        _error(answer, 422, "invalid_request")
    answer = client.post(f"{url}/sources", json={**SOURCE, "url": "example.org"}, headers=A)
    _error(answer, 422, "invalid_address")
    assert _sent(client, "GET", f"{url}/sources")["sources"] == []
    for number in range(MAX_SOURCES):
        _sent(client, "POST", f"{url}/sources", json={**SOURCE, "title": f"Survey {number}"})
    _error(client.post(f"{url}/sources", json=SOURCE, headers=A), 503, "at_capacity")


def test_the_same_source_a_second_time_is_refused(client: TestClient, url: str) -> None:
    """The research would list the two as one."""
    _sent(client, "POST", f"{url}/sources", json=SOURCE)
    again = {**SOURCE, "dated": "2026-05-03"}
    answer = client.post(f"{url}/sources", json=again, headers=A)
    message = _error(answer, 409, "conflict")["message"]
    assert message == "The campaign has this text already, as the source 'Survey'."
    other = {**SOURCE, "title": "Notes"}
    _, second = _sent(client, "POST", f"{url}/sources", json=other)["sources"]
    path = f"{url}/sources/{second['id']}"
    answer = client.put(path, json={**again, "revision": 1}, headers=A)
    _error(answer, 409, "conflict")
    listed = _sent(client, "GET", f"{url}/sources")
    assert [source["title"] for source in listed["sources"]] == ["Survey", "Notes"]
    assert listed["campaign_revision"] == 3


def test_a_key_that_makes_a_source_too_long_is_no_reason_to_cut_it(tmp_path: Path) -> None:
    """A key of the server in a source is replaced by a mark, which can be longer than the key."""
    short = "k-0123456"
    built = Platform(_settings(tmp_path, api_keys=f"{ALPHA},{short}"))
    try:
        with _client(built) as client:
            campaign = _create(client, workflow="full-campaign", brief=BRIEF)
            url = f"/api/v2/campaigns/{campaign['id']}/sources"
            text = f"{short} {'x' * (MAX_SOURCE_CHARS - 10)}"
            answer = client.post(url, json={**SOURCE, "text": text}, headers=A)
            message = _error(answer, 400, "bad_request")["message"]
            assert "too long" in message and short not in answer.text
            assert _sent(client, "GET", url)["sources"] == []
            (source,) = _sent(client, "POST", url, json={**SOURCE, "text": text[:-1]})["sources"]
            assert source["text"] == f"[REDACTED] {'x' * (MAX_SOURCE_CHARS - 11)}"
    finally:
        built.close()


def test_a_source_is_only_for_its_owner(client: TestClient, url: str) -> None:
    (source,) = _sent(client, "POST", f"{url}/sources", json=SOURCE)["sources"]
    path = f"{url}/sources/{source['id']}"
    for answer in (
        client.get(f"{url}/sources", headers=B),
        client.post(f"{url}/sources", json=SOURCE, headers=B),
        client.put(path, json={**SOURCE, "revision": 1}, headers=B),
        client.delete(path, params={"revision": 1}, headers=B),
    ):
        _error(answer, 404, "not_found")
    assert _sent(client, "GET", f"{url}/sources")["sources"] == [source]


def test_the_plan_names_the_steps_that_a_new_source_reaches(
    client: TestClient, platform: Platform, url: str
) -> None:
    """The person sees it before they generate, and an old plan is not started."""
    _sent(client, "PATCH", url, json={"revision": 1, "skip_steps": ["visuals"]})
    assert client.post(f"{url}/generate", json={"revision": 2}, headers=A).status_code == 202
    assert platform.runs.wait(30)
    assert _sent(client, "GET", f"{url}/plan")["up_to_date"] is True
    _sent(client, "POST", f"{url}/sources", json=SOURCE)
    plan = _sent(client, "GET", f"{url}/plan")
    assert {s["id"] for s in plan["steps"] if s["status"] == "taken_over"} == set()
    assert plan["expected_calls"] == plan["all_calls"] > 0
    texts = _sent(client, "GET", url)["content"]
    assert texts and all(text["outdated_by"] == ["sources"] for text in texts)
    _error(client.post(f"{url}/generate", json={"revision": 2}, headers=A), 409, "conflict")


def test_no_word_of_a_source_is_in_the_log_of_the_server(
    client: TestClient, platform: Platform, url: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="campaign_forge"):
        (source,) = _sent(client, "POST", f"{url}/sources", json=SOURCE)["sources"]
        path = f"{url}/sources/{source['id']}"
        client.put(path, json={**SOURCE, "revision": 7}, headers=A)
        client.post(f"{url}/sources", json={**SOURCE, "url": "coffee://drink"}, headers=A)
        client.post(f"{url}/sources", json={**SOURCE, "dated": "coffee"}, headers=A)
        started = client.post(f"{url}/generate", json={"revision": 2}, headers=A)
        assert started.status_code == 202 and platform.runs.wait(30)
    assert caplog.records  # those of the run
    assert "coffee" not in caplog.text and "Survey" not in caplog.text
