"""``/api/v2/campaign-types/suggestions``: a suggested type of campaign (ADR-072)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.config import Settings
from campaign_forge.orchestration.engine import WorkflowEngine
from campaign_forge.orchestration.templates import default_registry
from campaign_forge.providers import FakeProvider, ProviderRouter
from campaign_forge.services import Platform

KEY = {"X-API-Key": "key-alpha-0123456789"}
OTHER_KEY = {"X-API-Key": "key-beta-0123456789"}
PATH = "/api/v2/campaign-types/suggestions"
BRIEF = {
    "product_name": "Lumo Fold",
    "product_description": "A desk lamp that folds flat.",
    "target_audience": "students",
    "goal": "pre-orders",
    "tone": "plain",
    "channels": ["email"],
}
ANSWER = {"template": "full-campaign", "disabled_steps": ["social"], "rationale": "Email only."}


def _platform(tmp_path: Path, **settings: Any) -> Platform:
    config = Settings(
        _env_file=None,  # type: ignore[call-arg]
        **{
            "provider": "groq",
            "groq_api_key": "not-a-real-key-0123456789",
            "memory_db": tmp_path / "memory.db",
            "runs_dir": tmp_path / "runs",
            "api_keys": f"{KEY['X-API-Key']},{OTHER_KEY['X-API-Key']}",
            **settings,
        },
    )
    model = FakeProvider(json.dumps(ANSWER), name="groq")
    router = ProviderRouter(config, providers={"groq": model})
    return Platform(config, engine=WorkflowEngine(default_registry(), router))


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(tmp_path)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform), headers=KEY) as opened:
        yield opened


def test_a_type_is_suggested_and_then_used(client: TestClient, platform: Platform) -> None:
    started = client.post(PATH, json={"brief": BRIEF})
    assert started.status_code == 202, started.text
    url = f"{PATH}/{started.json()['id']}"
    assert platform.runs.wait(30)
    found = client.get(url).json()
    assert found == {
        "id": started.json()["id"],
        "running": False,
        "workflow": "full-campaign",
        "leave_out": [{"id": "social", "name": "Social media"}],
        "reason": "Email only.",
        "problem": None,
        "retry_after": None,
        "simulated": False,
    }
    assert client.get("/api/v2/campaigns").json()["campaigns"] == []  # a person uses it, or nobody

    left_out = [step["id"] for step in found["leave_out"]]
    body = {"name": "A", "workflow": found["workflow"], "brief": BRIEF, "skip_steps": left_out}
    created = client.post("/api/v2/campaigns", json=body)
    assert created.status_code == 201, created.text
    assert created.json()["skip_steps"] == ["social"]
    plan = client.get(f"/api/v2/campaigns/{created.json()['id']}/plan").json()
    assert {s["id"]: s["status"] for s in plan["steps"]}["social"] == "skipped"


def test_a_suggestion_of_somebody_else_is_not_there(client: TestClient, platform: Platform) -> None:
    started = client.post(PATH, json={"brief": BRIEF}).json()
    assert platform.runs.wait(30)
    assert client.get(f"{PATH}/{started['id']}", headers=OTHER_KEY).status_code == 404
    assert client.get(f"{PATH}/nothing").status_code == 404


def test_a_brief_with_gaps_is_refused_with_their_names(client: TestClient) -> None:
    answer = client.post(PATH, json={"brief": {**BRIEF, "goal": " "}})
    assert answer.status_code == 422
    error = answer.json()["error"]
    assert (error["type"], error["details"]) == ("incomplete_brief", ["goal: missing"])
    assert client.post(PATH, json={"brief": BRIEF, "type": "x"}).status_code == 422


def test_it_counts_as_a_start_of_work_for_a_model(tmp_path: Path) -> None:
    platform = _platform(tmp_path, api_run_limit=1)
    try:
        with TestClient(create_app(platform.settings, platform=platform), headers=KEY) as client:
            assert client.post(PATH, json={"brief": BRIEF}).status_code == 202
            limited = client.post(PATH, json={"brief": BRIEF})
            assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
    finally:
        platform.close()
