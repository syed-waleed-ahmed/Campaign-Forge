"""What the critic of a run said of a text reaches the person who approves it."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.agents.library import critic
from campaign_forge.api import create_app
from campaign_forge.config import Settings
from campaign_forge.services import Platform

from .agent_helpers import EXAMPLE_BRIEF

KEY = {"X-API-Key": "key-alpha-0123456789"}
BRIEF = json.loads(EXAMPLE_BRIEF.model_dump_json())
LIMIT = 0.7


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
        api_keys=KEY["X-API-Key"],
        api_rate_limit=1000,
        api_run_limit=1000,
    )
    built = Platform(settings)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as client:
        yield client


def _get(client: TestClient, url: str, **params: Any) -> dict[str, Any]:
    answer = client.get(url, params=params, headers=KEY)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def _written(client: TestClient, platform: Platform) -> tuple[str, dict[str, Any]]:
    """A campaign with its emails written. Returns the address of the emails and their line."""
    body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=body, headers=KEY).json()
    url = f"/api/v2/campaigns/{campaign['id']}"
    started = client.post(f"{url}/generate", json={"revision": 1}, headers=KEY)
    assert started.status_code == 202, started.text
    assert platform.runs.wait(30)
    line = next(c for c in _get(client, url)["content"] if c["name"] == "email")
    return f"{url}/content/{line['id']}", line


def test_a_text_says_what_the_critic_of_its_run_said(
    client: TestClient, platform: Platform
) -> None:
    text, line = _written(client, platform)
    assert line["critic_passed"] is True

    note = _get(client, text)["critic"]
    assert (note["passed"], note["threshold"]) == (True, LIMIT)
    assert note["score"] >= LIMIT
    step = _get(client, f"/api/v2/runs/{note['run_id']}/steps/{note['step_id']}")
    assert step["review_html"]


def test_a_score_below_the_limit_reaches_the_person_who_approves(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On 2026-12-31 the ads of a live campaign scored 0.60, and only the run said so."""
    monkeypatch.setattr(critic, "review_score", lambda checklist: 0.6)
    text, line = _written(client, platform)
    assert line["critic_passed"] is False

    note = _get(client, text)["critic"]
    assert (note["passed"], note["score"], note["threshold"]) == (False, 0.6, LIMIT)
    step = _get(client, f"/api/v2/runs/{note['run_id']}/steps/{note['step_id']}")
    assert step["review_html"]

    # It is advice: the person still decides, and the note stays with the version.
    approved = client.post(f"{text}/approval", json={"version": 1}, headers=KEY)
    assert approved.status_code == 200, approved.text
    assert (approved.json()["review"], approved.json()["critic"]) == ("approved", note)


def test_a_version_that_a_person_wrote_has_no_verdict(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(critic, "review_score", lambda checklist: 0.6)
    text, _ = _written(client, platform)
    first = _get(client, text)
    data = json.loads(json.dumps(first["data"]))
    data["emails"][0]["subject"] = "A subject that a person wrote"
    saved = client.post(f"{text}/versions", json={"base_version": 1, "data": data}, headers=KEY)
    assert saved.status_code == 201, saved.text
    assert (saved.json()["version"]["number"], saved.json()["critic"]) == (2, None)

    campaign = _get(client, text.rsplit("/content/", 1)[0])
    line = next(c for c in campaign["content"] if c["name"] == "email")
    assert (line["version"], line["critic_passed"]) == (2, None)
    assert _get(client, text, version=1)["critic"] == first["critic"]


@pytest.mark.parametrize("damage", ["gone", "unreadable"])
def test_the_verdict_does_not_need_the_record_of_the_run(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    monkeypatch.setattr(critic, "review_score", lambda checklist: 0.6)
    text, _ = _written(client, platform)
    run_id = _get(client, text)["critic"]["run_id"]
    (record,) = platform.settings.runs_dir.rglob(f"{run_id}.json")
    if damage == "gone":
        record.unlink()
    else:
        record.write_text("{", encoding="utf-8")

    assert _get(client, text)["critic"] == {
        "passed": False,
        "score": None,
        "threshold": None,
        "run_id": None,
        "step_id": None,
    }


def test_the_score_of_a_text_that_the_run_wrote_again_is_not_shown(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`runs resume --rerun` writes the text of a step again, and the critic reads that one."""
    monkeypatch.setattr(critic, "review_score", lambda checklist: 0.6)
    text, _ = _written(client, platform)
    note = _get(client, text)["critic"]
    assert note["score"] == 0.6

    # The step now holds another text. It failed as well, with another score.
    (path,) = platform.settings.runs_dir.rglob(f"{note['run_id']}.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    step = record["steps"][note["step_id"]]
    first = step["artifact_id"]
    again = first[:-1] + ("0" if first[-1] != "0" else "1")
    record["artifacts"][again] = {**record["artifacts"][first], "id": again}
    step["artifact_id"], step["review_score"] = again, 0.5
    path.write_text(json.dumps(record), encoding="utf-8")

    assert _get(client, text)["critic"] == {
        "passed": False,
        "score": None,
        "threshold": None,
        "run_id": None,
        "step_id": None,
    }
