"""``GET /api/v2/campaigns/{id}/run``: how far a run is, also when another process executes it."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.providers import FakeProvider
from campaign_forge.services import Platform

from .test_api_v2 import A, _client, _create, _error, _settings


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with _client(platform) as test_client:
        yield test_client


@pytest.fixture
def second(platform: Platform, tmp_path: Path) -> Iterator[TestClient]:
    """Another server on the same files. It shares no memory with the first one."""
    other = Platform(_settings(tmp_path))
    with _client(other) as test_client:
        yield test_client
    other.close()


class Pause:
    """The model does not answer the copywriter until :meth:`end`."""

    def __init__(self, platform: Platform) -> None:
        self._go = threading.Event()
        self._platform = platform
        platform.engine.router.add_provider("fake", FakeProvider(self._respond))

    def _respond(self, request: Any) -> str:
        if request.metadata["agent"] == "copywriter":
            assert self._go.wait(30)
        return offline_responder(request)

    def end(self) -> None:
        self._go.set()
        assert self._platform.runs.wait(30)


def _finished(run: dict[str, Any]) -> set[str]:
    return {step["id"] for step in run["steps"] if step["status"] == "succeeded"}


def _until(client: TestClient, url: str, step: str) -> dict[str, Any]:
    for _ in range(500):
        run = client.get(f"{url}/run", headers=A).json()
        if "steps" in run and step in _finished(run):
            return dict(run)
        time.sleep(0.01)
    raise AssertionError(f"{step} did not finish: {run}")


def _start(client: TestClient) -> str:
    url = f"/api/v2/campaigns/{_create(client, workflow='full-campaign')['id']}"
    _error(client.get(f"{url}/run", headers=A), 404, "not_found")
    assert client.post(f"{url}/generate", json={"revision": 1}, headers=A).status_code == 202
    return url


def test_the_run_alone_is_the_run_of_the_campaign(client: TestClient, platform: Platform) -> None:
    pause = Pause(platform)
    url = _start(client)
    run = _until(client, url, "strategy")
    assert run["running"] and run["status"] == "running" and run["can_cancel"]
    assert run["texts"] == ["plan"]
    # The finished text is there while the rest of the run goes on.
    campaign = client.get(url, headers=A).json()
    assert [text["name"] for text in campaign["content"]] == ["plan"]
    pause.end()
    answer = client.get(f"{url}/run", headers=A)
    campaign = client.get(url, headers=A)
    assert answer.json() == campaign.json()["run"] and answer.json()["status"] == "completed"
    assert set(answer.json()["texts"]) == {text["name"] for text in campaign.json()["content"]}
    assert len(answer.content) < len(campaign.content)


def test_a_run_of_another_process_is_followed_and_not_started_twice(
    client: TestClient, platform: Platform, second: TestClient
) -> None:
    pause = Pause(platform)
    url = _start(client)
    run = _until(second, url, "strategy")
    # Not "interrupted": the lock says that its process is alive.
    assert run["running"] and run["status"] == "running"
    assert not run["can_resume"] and not run["can_cancel"]
    assert [t["name"] for t in second.get(url, headers=A).json()["content"]] == ["plan"]
    execution = f"/api/v1/executions/{run['id']}"
    assert second.get(execution, headers=A).json()["running"]
    message = _error(second.post(f"{url}/cancel", headers=A), 409, "conflict")["message"]
    assert "another process" in message
    _error(second.post(f"{url}/resume", headers=A), 409, "conflict")
    _error(second.post(f"{execution}/resume", headers=A), 409, "conflict")
    _error(second.post(f"{url}/generate", json={"revision": 1}, headers=A), 409, "conflict")

    pause.end()
    done = second.get(f"{url}/run", headers=A).json()
    assert done == client.get(f"{url}/run", headers=A).json()
    assert done["status"] == "completed" and not done["running"]
    assert not second.get(execution, headers=A).json()["running"]
