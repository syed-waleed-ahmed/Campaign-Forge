"""Pausing a run, and ``/api/v2/runs``: every run of a person, step by step."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.agents.schemas import ADS_KIND, AUDIENCE_KIND, FACT_CHECK_KIND
from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.config import Settings
from campaign_forge.core import InputSpec, RunContext
from campaign_forge.core.events import Event, EventType
from campaign_forge.domain import Artifact, Scope
from campaign_forge.exceptions import QuotaExhaustedError, RunNotFoundError, RunStateError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import RunRecord, RunStatus, StepStatus, WorkflowEngine
from campaign_forge.orchestration.factory import build_engine
from campaign_forge.orchestration.state import MAX_EVENTS
from campaign_forge.orchestration.templates import get_template
from campaign_forge.services import Platform
from campaign_forge.services.findings import title_of
from campaign_forge.services.locks import RunLocks
from campaign_forge.storage import CampaignStore

from .agent_helpers import EXAMPLE_BRIEF
from .orchestration_helpers import TEXT_KIND, make_agent, make_engine, step, topic, workflow

ALPHA = "key-alpha-0123456789"
BETA = "key-beta-0123456789"
A = {"X-API-Key": ALPHA}
B = {"X-API-Key": BETA}
MINE = scope_for(ALPHA)
RUNS = "/api/v2/runs"
BRIEF = json.loads(EXAMPLE_BRIEF.model_dump_json())


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": f"{ALPHA},{BETA}",
        "api_rate_limit": 1000,
        "api_run_limit": 1000,
        **overrides,
    }
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as client:
        yield client


def _get(client: TestClient, url: str, **params: Any) -> dict[str, Any]:
    answer = client.get(url, params=params, headers=A)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def _error(response: Any, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error: dict[str, Any] = response.json()["error"]
    assert error["type"] == kind
    return error


# --------------------------------------------------------------------------- #
# Pausing in the engine
# --------------------------------------------------------------------------- #
class _Gate:
    """An agent that waits until the test lets it go on."""

    def __init__(self) -> None:
        self.reached, self.open = threading.Event(), threading.Event()

    def __call__(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> str:
        self.reached.set()
        assert self.open.wait(60)
        return "done"


def _in_background(work: Callable[[], object]) -> threading.Thread:
    thread = threading.Thread(target=work)
    thread.start()
    return thread


def _pause_during(engine: WorkflowEngine, gate: _Gate, definition: Any) -> RunRecord:
    thread = _in_background(lambda: engine.start(definition, topic(), run_id="run-1"))
    assert gate.reached.wait(60)
    engine.pause("run-1")
    assert engine.pausing("run-1")
    gate.open.set()
    thread.join(10)
    assert not engine.pausing("run-1")
    return engine.get("run-1")


def test_a_pause_lets_the_running_step_finish_and_a_resume_goes_on() -> None:
    gate, after = _Gate(), make_agent("next")
    slow = make_agent("slow", behaviour=gate)
    engine, _ = make_engine(slow, after)
    definition = workflow(step("a", "slow"), step("b", "next", after=("a",)))
    record = _pause_during(engine, gate, definition)
    assert (record.status, record.status_reason) == (RunStatus.PAUSED, "paused by user")
    assert record.resume_after is None
    assert [s.status for s in record.steps.values()] == [StepStatus.SUCCEEDED, StepStatus.PENDING]
    assert after.calls == []  # type: ignore[attr-defined]

    assert engine.resume("run-1").status is RunStatus.COMPLETED
    assert len(slow.calls) == len(after.calls) == 1  # type: ignore[attr-defined]


def test_a_pause_during_the_last_step_changes_nothing() -> None:
    gate = _Gate()
    engine, _ = make_engine(make_agent("slow", behaviour=gate))
    record = _pause_during(engine, gate, workflow(step("a", "slow")))
    assert record.status is RunStatus.COMPLETED


def test_a_pause_does_not_hide_an_approval() -> None:
    gate = _Gate()
    engine, _ = make_engine(make_agent("quick"), make_agent("slow", behaviour=gate))
    definition = workflow(
        step("a", "quick", approval=True), step("b", "slow"), step("c", "quick", after=("b",))
    )
    record = _pause_during(engine, gate, definition)
    assert record.status is RunStatus.WAITING_FOR_APPROVAL
    assert record.steps["c"].status is StepStatus.PENDING
    assert engine.approve("run-1", "a").status is RunStatus.COMPLETED


def test_only_a_run_that_executes_here_can_be_paused() -> None:
    engine, _ = make_engine(make_agent("quick"))
    engine.start(workflow(step("a", "quick")), topic(), run_id="run-1")
    with pytest.raises(RunStateError, match="not executing here"):
        engine.pause("run-1")
    with pytest.raises(RunNotFoundError):
        engine.pause("run-1", scope=Scope(org_id="other", user_id="other"))


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #
def _start(engine: WorkflowEngine, scope: Scope, run_id: str, workflow_id: str = "ad-pack") -> None:
    engine.start(get_template(workflow_id), {"brief": EXAMPLE_BRIEF}, scope=scope, run_id=run_id)


def test_the_list_has_the_runs_of_every_interface(client: TestClient, platform: Platform) -> None:
    created = client.post(
        "/api/v2/campaigns",
        json={"name": "Summer", "workflow": "email-sequence", "brief": BRIEF},
        headers=A,
    ).json()
    client.post(f"/api/v2/campaigns/{created['id']}/generate", json={"revision": 1}, headers=A)
    body = {"brief": BRIEF, "workflow": "ad-pack"}
    script = client.post("/api/v1/campaigns", json=body, headers=A).json()["id"]
    assert platform.runs.wait(30)
    _start(build_engine(platform.settings), MINE, "run-other-process")

    page = _get(client, RUNS)
    assert page["total"] == len(page["runs"]) == 3
    assert (page["unreadable"], page["next"]) == ([], None)
    other, second, first = page["runs"]
    assert (other["id"], second["id"]) == ("run-other-process", script)
    assert other["campaign"] is None and second["campaign"] is None
    assert first["campaign"] == {"id": created["id"], "name": "Summer"}
    assert (first["status"], first["workflow"]) == ("completed", "Email sequence")
    assert first["steps_done"] == first["steps_total"] > 0 and first["steps_failed"] == 0
    assert first["llm_calls"] > 0 and first["total_tokens"] > 0


def test_the_command_line_and_the_local_app_share_their_runs(platform: Platform) -> None:
    _start(build_engine(platform.settings), Scope.local(), "run-cli")
    assert [x.summary.run_id for x in platform.run_views.page(Scope.local(), limit=9).lines] == [
        "run-cli"
    ]
    assert platform.run_views.page(MINE, limit=9).lines == []


def test_pages_do_not_shift_when_a_run_is_added(client: TestClient, platform: Platform) -> None:
    for number in range(5):
        _start(platform.engine, MINE, f"run-{number}")
    first = _get(client, RUNS, limit=2)
    _start(platform.engine, MINE, "run-new")
    second = _get(client, RUNS, limit=2, cursor=first["next"])
    third = _get(client, RUNS, limit=2, cursor=second["next"])
    pages = [[run["id"] for run in page["runs"]] for page in (first, second, third)]
    assert pages == [["run-4", "run-3"], ["run-2", "run-1"], ["run-0"]]
    assert (first["total"], third["total"], third["next"]) == (5, 6, None)
    _error(client.get(RUNS, params={"cursor": "wrong"}, headers=A), 422, "invalid_request")


def test_the_list_can_be_filtered_by_status(client: TestClient, platform: Platform) -> None:
    for number in range(3):
        _start(platform.engine, MINE, f"run-{number}")
    stopped = platform.engine.get("run-1", scope=MINE)
    stopped.status = RunStatus.RUNNING  # its process died, or another one works on it
    platform.engine.store.save(stopped)
    assert [r["id"] for r in _get(client, RUNS, status="interrupted")["runs"]] == ["run-1"]
    completed = _get(client, RUNS, status="completed", limit=1)
    assert (completed["total"], completed["runs"][0]["id"]) == (2, "run-2")
    assert completed["next"] and _get(client, RUNS, status="running")["total"] == 0
    _error(client.get(RUNS, params={"status": "odd"}, headers=A), 422, "invalid_request")


# --------------------------------------------------------------------------- #
# One run
# --------------------------------------------------------------------------- #
def test_the_numbers_of_the_steps_add_up(client: TestClient, platform: Platform) -> None:
    _start(platform.engine, MINE, "run-1", "full-campaign")
    run = _get(client, f"{RUNS}/run-1")
    assert (run["status"], run["running"], run["simulated"]) == ("completed", False, True)
    assert [run[f"can_{what}"] for what in ("resume", "pause", "cancel", "decide")] == [False] * 4
    steps = run["steps"]
    for total, name in (("llm_calls", "calls"), ("input_tokens",) * 2, ("output_tokens",) * 2):
        assert run[total] == sum(s[name] for s in steps) > 0
    copy = next(s for s in steps if s["id"] == "copy")
    assert copy["models"] == ["fake/fake-model"] and copy["calls"] > 1  # the writer and the critic
    assert copy["seconds"] >= 0 and copy["retries"] == 0 and copy["review_score"] > 0
    assert copy["result"] == {"title": "Core copy", "kind": "content.core_copy@1", "text": None}
    assert run["limits"]["max_llm_calls"] >= run["llm_calls"]
    assert not run["events_cut"] and "html" not in copy

    detail = _get(client, f"{RUNS}/run-1/steps/copy")
    assert detail["step"] == copy and len(detail["calls"]) == copy["calls"]
    assert detail["data"]["tagline"] in detail["html"] and detail["review_html"]
    assert detail["claims"] == [] and not detail["can_decide"]


def test_a_result_shows_its_claims_with_basis_verdict_and_source(
    client: TestClient, platform: Platform
) -> None:
    _start(platform.engine, MINE, "run-1", "competitor-report")
    detail = _get(client, f"{RUNS}/run-1/steps/competitors")
    assert detail["step"]["result"]["title"] == "Competitors"
    cited = [c for c in detail["claims"] if c["basis"] == "external_source"]
    sources = {source["id"]: source for source in detail["sources"]}
    assert cited and all(set(c["source_ids"]) <= set(sources) for c in cited)
    assert {c["verdict"] for c in cited} == {"supported"}
    guess = next(c for c in detail["claims"] if c["basis"] == "model_assumption")
    assert guess["verdict"] is None and guess["source_ids"] == []
    assert all(source["excerpt"] and source["retrieved_at"] for source in sources.values())

    record = platform.engine.get("run-1", scope=MINE)
    check = next(a for a in record.artifacts.values() if a.kind == FACT_CHECK_KIND)
    record.artifacts[check.id] = check.model_copy(update={"data": {"claims": "damaged"}})
    platform.engine.store.save(record)
    damaged = _get(client, f"{RUNS}/run-1/steps/competitors")
    assert {c["verdict"] for c in damaged["claims"]} == {None}


def test_a_text_of_a_campaign_names_its_version(client: TestClient, platform: Platform) -> None:
    body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=body, headers=A).json()
    url = f"/api/v2/campaigns/{campaign['id']}"
    client.post(f"{url}/generate", json={"revision": 1}, headers=A)
    assert platform.runs.wait(30)
    campaign = _get(client, url)
    run = _get(client, f"{RUNS}/{campaign['run']['id']}")
    assert run["campaign"] == {"id": campaign["id"], "name": "Summer"}
    texts = {s["result"]["title"]: s["result"]["text"] for s in run["steps"] if s["result"]}
    assert texts["Audience research"] is None  # a report stays with the run
    email = next(c for c in campaign["content"] if c["name"] == "email")
    assert texts["Email sequence"] == {"id": email["id"], "version": 1}


def test_a_change_of_one_text_is_a_run_with_its_campaign(
    client: TestClient, platform: Platform
) -> None:
    body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=body, headers=A).json()
    url = f"/api/v2/campaigns/{campaign['id']}"
    client.post(f"{url}/generate", json={"revision": 1}, headers=A)
    assert platform.runs.wait(30)
    email = next(c for c in _get(client, url)["content"] if c["name"] == "email")
    text = f"{url}/content/{email['id']}"
    change = {"base_version": 1, "instruction": "Shorter", "part": "emails.1"}
    client.post(f"{text}/refine", json=change, headers=A)
    assert platform.runs.wait(30)
    client.post(f"{text}/options", json={"base_version": 2, "part": "emails.0"}, headers=A)
    assert platform.runs.wait(30)

    options, changed, _ = _get(client, RUNS)["runs"]
    for run in (options, changed):
        assert run["campaign"] == {"id": campaign["id"], "name": "Summer"}
        assert (run["status"], run["steps_done"], run["steps_total"]) == ("completed", 1, 1)
        assert run["llm_calls"] == 1
    assert (options["workflow"], changed["workflow"]) == (
        "Options for Email sequence",
        "Change of Email sequence",
    )
    (step,) = _get(client, f"{RUNS}/{changed['id']}")["steps"]
    assert step["name"] == "Email marketing"
    assert step["result"]["text"] == {"id": email["id"], "version": 2}
    (step,) = _get(client, f"{RUNS}/{options['id']}")["steps"]
    assert (step["result"]["title"], step["result"]["text"]) == ("Options", None)
    html = _get(client, f"{RUNS}/{options['id']}/steps/{step['id']}")["html"]
    assert "<h3>Option 3</h3>" in html and "<strong>Preview text:</strong>" in html
    assert "<code" not in html


# --------------------------------------------------------------------------- #
# Approving
# --------------------------------------------------------------------------- #
def _waiting(platform: Platform, run_id: str = "run-1") -> str:
    definition = get_template("ad-pack")
    steps = [s.model_copy(update={"approval": s.id == "ads"}) for s in definition.steps]
    gated = definition.model_copy(update={"steps": tuple(steps)})
    platform.engine.start(gated, {"brief": EXAMPLE_BRIEF}, scope=MINE, run_id=run_id)
    return f"{RUNS}/{run_id}"


def test_a_person_edits_and_approves_a_waiting_step(client: TestClient, platform: Platform) -> None:
    url = _waiting(platform)
    run = _get(client, url)
    assert (run["status"], run["can_decide"], run["can_resume"]) == (
        "waiting_for_approval",
        True,
        False,
    )
    waiting = _get(client, f"{url}/steps/ads")
    assert waiting["can_decide"] and waiting["step"]["status"] == "waiting_for_approval"
    data = waiting["data"]
    long = "A headline far over thirty characters"
    data["variants"][0].update(platform="google ads", headline=long)
    refused = client.post(f"{url}/steps/ads/approve", json={"data": data}, headers=A)
    assert any("headline" in d for d in _error(refused, 422, "invalid_edit")["details"])
    assert _get(client, url) == run  # nothing changed, it still waits

    data["variants"][0]["headline"] = "Written by hand"
    body = {"data": data, "comment": "Shorter"}
    answer = client.post(f"{url}/steps/ads/approve", json=body, headers=A)
    assert answer.status_code == 202, answer.text
    assert platform.runs.wait(30)
    done = _get(client, url)
    assert done["status"] == "completed" and not done["can_decide"]
    ads = _get(client, f"{url}/steps/ads")
    assert "Written by hand" in ads["html"] and "edited by reviewer" in ads["step"]["notes"]
    assert ads["step"]["detail"] == "Shorter" and not ads["can_decide"]
    again = client.post(f"{url}/steps/ads/approve", json={}, headers=A)
    _error(again, 409, "conflict")


def test_a_waiting_result_has_its_language_and_the_limits_of_its_budget(
    client: TestClient, platform: Platform
) -> None:
    definition = get_template("full-campaign")
    steps = [s.model_copy(update={"approval": s.id == "strategy"}) for s in definition.steps]
    gated = definition.model_copy(update={"steps": tuple(steps)})
    options = {"language": "it", "budget": {"amount": 5000, "currency": "EUR"}}
    brief = CampaignBrief.model_validate({**EXAMPLE_BRIEF.model_dump(mode="json"), **options})
    platform.engine.start(gated, {"brief": brief}, scope=MINE, run_id="run-1")
    url = f"{RUNS}/run-1/steps"
    plan = _get(client, f"{url}/strategy")
    assert plan["can_decide"] and plan["data"]["budget"] == options["budget"]
    assert "channels[].budget_weight" in plan["limits"]["fields"]
    assert plan["language"] is None  # it is for the team, in English
    answer = client.post(f"{url}/strategy/approve", json={"data": plan["data"]}, headers=A)
    assert answer.status_code == 202, answer.text
    assert platform.runs.wait(30)
    assert _get(client, f"{url}/email")["language"] == "it"


def test_a_rejection_ends_the_run_and_keeps_its_results(
    client: TestClient, platform: Platform
) -> None:
    url = _waiting(platform)
    body = {"comment": "Not our tone"}
    assert client.post(f"{url}/steps/ads/reject", json=body, headers=A).status_code == 200
    assert platform.runs.wait(30)
    run = _get(client, url)
    assert (run["status"], run["reason"]) == ("cancelled", "step ads rejected")
    ads = next(s for s in run["steps"] if s["id"] == "ads")
    assert (ads["status"], ads["error"]) == ("failed", "Not our tone")
    assert _get(client, f"{url}/steps/copy")["html"]


# --------------------------------------------------------------------------- #
# Pause, resume and cancel
# --------------------------------------------------------------------------- #
@pytest.fixture
def slow(tmp_path: Path) -> Iterator[tuple[TestClient, Platform, _Gate]]:
    """A run whose first step waits for the test."""
    gate = _Gate()
    first = make_agent("slow", behaviour=gate)
    engine, _ = make_engine(first, make_agent("next"))
    platform = Platform(_settings(tmp_path), engine=engine)
    definition = workflow(step("a", "slow"), step("b", "next", after=("a",)))
    platform.runs.start(definition, topic(), scope=MINE, run_id="run-1")
    assert gate.reached.wait(60)
    with TestClient(create_app(platform.settings, platform=platform)) as client:
        yield client, platform, gate
    gate.open.set()
    platform.close()


def test_a_run_is_paused_and_resumed_over_http(slow: tuple[TestClient, Platform, _Gate]) -> None:
    client, platform, gate = slow
    url = f"{RUNS}/run-1"
    run = _get(client, url)
    assert (run["status"], run["can_pause"], run["pausing"]) == ("running", True, False)
    assert run["steps"][0]["status"] == "running" and run["steps"][0]["seconds"] >= 0
    pausing = client.post(f"{url}/pause", headers=A).json()
    assert (pausing["status"], pausing["pausing"], pausing["can_pause"]) == ("running", True, False)
    gate.open.set()
    assert platform.runs.wait(30)
    paused = _get(client, url)
    assert (paused["status"], paused["reason"]) == ("paused", "paused by user")
    assert paused["can_resume"] and not paused["pausing"]
    _error(client.post(f"{url}/pause", headers=A), 409, "conflict")
    assert client.post(f"{url}/resume", headers=A).status_code == 202
    assert platform.runs.wait(30)
    assert _get(client, url)["status"] == "completed"
    _error(client.post(f"{url}/resume", headers=A), 409, "conflict")


def test_a_run_is_cancelled_over_http(slow: tuple[TestClient, Platform, _Gate]) -> None:
    client, platform, gate = slow
    assert client.post(f"{RUNS}/run-1/cancel", headers=A).status_code == 200
    gate.open.set()
    assert platform.runs.wait(30)
    run = _get(client, f"{RUNS}/run-1")
    assert (run["status"], run["can_cancel"]) == ("cancelled", False)
    _error(client.post(f"{RUNS}/run-1/cancel", headers=A), 409, "conflict")


# --------------------------------------------------------------------------- #
# Deleting the record of a run
# --------------------------------------------------------------------------- #
def test_a_suggested_type_leaves_no_record_that_cannot_be_deleted(
    client: TestClient, platform: Platform
) -> None:
    """A type is suggested before there is a campaign, so no campaign takes its run along."""
    asked = client.post("/api/v2/campaign-types/suggestions", json={"brief": BRIEF}, headers=A)
    assert asked.status_code == 202, asked.text
    assert platform.runs.wait(30)
    url = f"{RUNS}/{asked.json()['id']}"
    run = _get(client, url)
    assert (run["workflow"], run["campaign"]) == ("Suggest a campaign type", None)
    assert run["can_delete"]

    assert client.delete(url, headers=A).status_code == 204
    _error(client.get(url, headers=A), 404, "not_found")
    _error(client.delete(url, headers=A), 404, "not_found")
    assert _get(client, RUNS)["total"] == 0
    assert list((platform.settings.runs_dir).rglob("run-*.json")) == []


def test_the_record_of_a_run_of_a_campaign_goes_only_with_the_campaign(
    client: TestClient, platform: Platform
) -> None:
    body = {"name": "Summer", "workflow": "email-sequence", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=body, headers=A).json()
    url = f"/api/v2/campaigns/{campaign['id']}"
    client.post(f"{url}/generate", json={"revision": 1}, headers=A)
    assert platform.runs.wait(30)
    run = f"{RUNS}/{_get(client, url)['run']['id']}"
    assert not _get(client, run)["can_delete"]

    error = _error(client.delete(run, headers=A), 409, "conflict")
    assert "'Summer'" in error["message"] and "campaign is deleted" in error["message"]
    assert _get(client, run)["status"] == "completed"
    email = next(c for c in _get(client, url)["content"] if c["name"] == "email")
    assert _get(client, f"{url}/content/{email['id']}")["version"]["number"] == 1


def test_a_run_that_executes_keeps_its_record(slow: tuple[TestClient, Platform, _Gate]) -> None:
    client, platform, gate = slow
    assert not _get(client, f"{RUNS}/run-1")["can_delete"]
    _error(client.delete(f"{RUNS}/run-1", headers=A), 409, "conflict")
    gate.open.set()
    assert platform.runs.wait(30)
    done = _get(client, f"{RUNS}/run-1")
    assert (done["status"], done["can_delete"]) == ("completed", True)
    assert client.delete(f"{RUNS}/run-1", headers=A).status_code == 204
    assert _get(client, RUNS)["total"] == 0


# --------------------------------------------------------------------------- #
# Tenants
# --------------------------------------------------------------------------- #
def test_another_tenant_finds_no_run(client: TestClient, platform: Platform) -> None:
    url = _waiting(platform)
    before = _get(client, url)
    paths = client.get("/openapi.json").json()["paths"]
    checked = 0
    for path, methods in paths.items():
        if not path.startswith(f"{RUNS}/{{run_id}}"):
            continue
        for method in methods:
            target = path.format(run_id="run-1", step_id="ads")
            body = {} if path.endswith(("approve", "reject")) else None
            _error(client.request(method, target, json=body, headers=B), 404, "not_found")
            checked += 1
    assert checked == 8
    assert _get(client, url) == before
    assert client.get(RUNS, headers=B).json()["total"] == 0


# --------------------------------------------------------------------------- #
# What a run took over, and runs of another server
# --------------------------------------------------------------------------- #
def _generate(client: TestClient, platform: Platform, campaign: str, **brief: Any) -> str:
    url = f"/api/v2/campaigns/{campaign}"
    body = {"revision": _get(client, url)["revision"], "brief": {**BRIEF, **brief}}
    changed = client.patch(url, json=body, headers=A).json()
    answer = client.post(f"{url}/generate", json={"revision": changed["revision"]}, headers=A)
    assert answer.status_code == 202, answer.text
    assert platform.runs.wait(30)
    return str(answer.json()["run"]["id"])


def test_a_step_that_was_taken_over_names_the_run_that_did_it(
    client: TestClient, platform: Platform
) -> None:
    new = {"name": "Summer", "workflow": "ad-pack", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=new, headers=A).json()["id"]
    first = _generate(client, platform, campaign)
    (copy,) = [
        text
        for text in _get(client, f"/api/v2/campaigns/{campaign}")["content"]
        if text["name"] == "copy"
    ]
    text = f"/api/v2/campaigns/{campaign}/content/{copy['id']}"
    data = {**_get(client, text)["data"], "tagline": "Changed by hand"}
    edit = {"base_version": 1, "data": data}
    assert client.post(f"{text}/versions", json=edit, headers=A).status_code == 201
    second = _generate(client, platform, campaign, channels=["linkedin"])

    before, after = _get(client, f"{RUNS}/{first}"), _get(client, f"{RUNS}/{second}")
    assert all(step["taken_from"] is None for step in before["steps"])
    steps = {step["id"]: step for step in after["steps"]}
    assert steps["ads"]["taken_from"] is None and steps["ads"]["calls"] > 0
    for name in ("audience", "positioning", "copy"):
        step = steps[name]
        assert step["taken_from"] == {"id": first, "started_at": step["taken_from"]["started_at"]}
        assert step["taken_from"]["started_at"] < after["created_at"]
        assert (step["attempts"], step["calls"], step["seconds"]) == (0, 0, None)
        assert step["edited"] == (name == "copy")
    assert after["llm_calls"] == sum(step["calls"] for step in after["steps"])
    detail = _get(client, f"{RUNS}/{second}/steps/copy")
    assert detail["step"]["taken_from"]["id"] == first and detail["calls"] == []
    assert "Changed by hand" in detail["html"]

    CampaignStore(platform._database).delete_scope(MINE)  # the records of the runs stay
    copy = next(s for s in _get(client, f"{RUNS}/{second}")["steps"] if s["id"] == "copy")
    assert copy["taken_from"] == {"id": first, "started_at": None}


def _executing(platform: Platform, run_id: str = "run-1") -> RunRecord:
    """A record as another process on the same data leaves it while it works."""
    _start(platform.engine, MINE, run_id)
    record = platform.engine.get(run_id, scope=MINE)
    record.status = RunStatus.RUNNING
    record.steps["ads"] = record.steps["ads"].model_copy(update={"status": StepStatus.RUNNING})
    platform.engine.store.save(record)
    return record


def test_a_run_of_another_server_is_running_and_is_left_to_it(
    client: TestClient, platform: Platform, tmp_path: Path
) -> None:
    _executing(platform)
    lock = RunLocks(tmp_path / "memory.db.running").acquire("run-1")
    assert lock is not None
    try:
        run = _get(client, f"{RUNS}/run-1")
        assert (run["status"], run["running"], run["elsewhere"]) == ("running", True, True)
        assert not any(run[f"can_{action}"] for action in ("pause", "resume", "cancel", "decide"))
        assert "interrupted" not in {step["status"] for step in run["steps"]}
        assert _get(client, RUNS, status="running")["total"] == 1
        for action in ("cancel", "pause", "resume"):
            answer = client.post(f"{RUNS}/run-1/{action}", headers=A)
            _error(answer, 409, "conflict")
            # The lock is of a file name and has no owner: it must not tell of the run.
            _error(client.post(f"{RUNS}/run-1/{action}", headers=B), 404, "not_found")
    finally:
        lock.release()
    run = _get(client, f"{RUNS}/run-1")
    assert (run["status"], run["elsewhere"], run["can_resume"]) == ("interrupted", False, True)


def test_a_run_that_ends_elsewhere_while_it_is_read_is_not_interrupted(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = _executing(platform)

    def ends(run_id: str) -> bool:
        record.status = RunStatus.COMPLETED
        platform.engine.store.save(record)
        return False

    monkeypatch.setattr(platform.runs, "runs_elsewhere", ends)
    assert _get(client, f"{RUNS}/run-1")["status"] == "completed"


def test_a_campaign_of_another_tenant_is_not_named(client: TestClient, platform: Platform) -> None:
    body = {"name": "Secret plan", "workflow": "email-sequence", "brief": BRIEF}
    campaign = client.post("/api/v2/campaigns", json=body, headers=B).json()
    url = f"/api/v2/campaigns/{campaign['id']}"
    client.post(f"{url}/generate", json={"revision": 1}, headers=B)
    assert platform.runs.wait(30)
    run_id = client.get(url, headers=B).json()["run"]["id"]
    _start(platform.engine, MINE, run_id)  # the same id in another scope
    assert _get(client, RUNS)["runs"][0]["campaign"] is None
    run = _get(client, f"{RUNS}/{run_id}")
    assert run["campaign"] is None
    assert not any(s["result"] and s["result"]["text"] for s in run["steps"])


# --------------------------------------------------------------------------- #
# Records that are damaged, old, long or not there yet
# --------------------------------------------------------------------------- #
def test_a_damaged_record_is_named_and_hides_nothing(
    client: TestClient, platform: Platform, tmp_path: Path
) -> None:
    for run_id in ("run-good", "run-broken"):
        _start(platform.engine, MINE, run_id)
    (path,) = (tmp_path / "runs").rglob("run-broken.json")
    path.write_text('{"run_id": "run-broken", "inputs": "private words', encoding="utf-8")
    page = _get(client, RUNS)
    assert ([run["id"] for run in page["runs"]], page["unreadable"]) == (
        ["run-good"],
        ["run-broken"],
    )
    for url in (f"{RUNS}/run-broken", f"{RUNS}/run-broken/steps/ads"):
        answer = client.get(url, headers=A)
        assert "damaged" in _error(answer, 500, "unreadable_run")["message"]
        assert "private words" not in answer.text and str(tmp_path) not in answer.text


def test_an_old_record_is_shown_as_far_as_it_goes(client: TestClient, platform: Platform) -> None:
    _start(platform.engine, MINE, "run-1")
    record = platform.engine.get("run-1", scope=MINE)
    data = json.loads(record.model_dump_json())
    data["events"] = [
        {**event, "data": {"provider": "groq"}}  # before the numbers were in the event
        for event in data["events"]
        if event["type"] == "llm_call_finished"
    ]
    ads = data["steps"]["ads"]
    ads.update(agent="gone_plugin", started_at=None)
    next(s for s in data["definition"]["steps"] if s["id"] == "ads")["agent"] = "gone_plugin"
    data["artifacts"][ads["artifact_id"]]["data"] = {"headline": "<b>old shape</b>"}
    platform.engine.store.save(RunRecord.model_validate(data))

    run = _get(client, f"{RUNS}/run-1")
    step_info = next(s for s in run["steps"] if s["id"] == "ads")
    assert (step_info["name"], step_info["seconds"]) == ("ads", None)
    assert step_info["models"] == ["groq/?"] and not step_info["usage_complete"]
    assert step_info["input_tokens"] == step_info["retries"] == 0
    detail = _get(client, f"{RUNS}/run-1/steps/ads")
    assert "old shape" in detail["html"] and "<b>" not in detail["html"]


def test_an_interrupted_run_says_which_step_did_not_finish(
    client: TestClient, platform: Platform
) -> None:
    _start(platform.engine, MINE, "run-1")
    record = platform.engine.get("run-1", scope=MINE)
    record.status = RunStatus.RUNNING
    state = record.steps["ads"]
    state.status, state.finished_at = StepStatus.RUNNING, None
    platform.engine.store.save(record)
    run = _get(client, f"{RUNS}/run-1")
    ads = next(s for s in run["steps"] if s["id"] == "ads")
    assert (run["status"], run["can_resume"]) == ("interrupted", True)
    assert (ads["status"], ads["seconds"]) == ("interrupted", None)


def test_twenty_steps_with_long_errors(client: TestClient, platform: Platform) -> None:
    def fail(inputs: Mapping[str, Artifact], ctx: RunContext) -> str:
        raise ValueError(f"{'no answer ' * 400}{ALPHA}")

    needs = (InputSpec(name="text", kind=TEXT_KIND),)
    engine, _ = make_engine(
        make_agent("quick"),
        make_agent("broken", behaviour=fail),
        make_agent("after", inputs=needs),
        settings=platform.settings,
        store=platform.engine.store,
    )
    steps = [step(f"s{n}", "broken" if n % 5 == 0 else "quick") for n in range(1, 20)]
    steps.append(step("s20", "after", inputs={"text": "step:s5"}))
    engine.start(workflow(*steps), topic(), scope=MINE, run_id="run-1")
    answer = client.get(f"{RUNS}/run-1", headers=A)
    run = answer.json()
    assert len(run["steps"]) == 20 and run["status"] == "failed" and run["can_resume"]
    failed = next(s for s in run["steps"] if s["id"] == "s5")
    assert (failed["error_type"], failed["result"]) == ("ValueError", None)
    assert len(failed["error"]) > 3000
    assert ALPHA not in answer.text  # the engine redacts before it saves
    assert run["steps"][-1]["status"] == "skipped" and "s5" in run["steps"][-1]["detail"]
    line = _get(client, RUNS)["runs"][0]
    assert (line["steps_total"], line["steps_done"], line["steps_failed"]) == (20, 16, 3)
    assert line["steps_skipped"] == 1
    _error(client.get(f"{RUNS}/run-1/steps/s5", headers=A), 404, "not_found")
    _error(client.get(f"{RUNS}/run-1/steps/none", headers=A), 404, "not_found")


def test_cut_events_a_fallback_and_retries_are_reported(
    client: TestClient, platform: Platform
) -> None:
    _start(platform.engine, MINE, "run-1")
    record = platform.engine.get("run-1", scope=MINE)
    fallback = Event(
        type=EventType.PROVIDER_FALLBACK, run_id="run-1", step_id="ads", data={"from": "gemini"}
    )
    call = Event(
        type=EventType.LLM_CALL_FINISHED,
        run_id="run-1",
        step_id="ads",
        data={"provider": "groq", "model": "m", "attempts": 3, "latency_s": 2.5},
    )
    record.events = [fallback, *[call] * MAX_EVENTS][:MAX_EVENTS]
    platform.engine.store.save(record)
    run = _get(client, f"{RUNS}/run-1")
    ads = next(s for s in run["steps"] if s["id"] == "ads")
    assert run["events_cut"] and ads["fallback_from"] == "gemini"
    assert ads["retries"] == 2 * (MAX_EVENTS - 1)


def test_a_run_that_could_not_start_shows_why(client: TestClient, platform: Platform) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise QuotaExhaustedError(f"no quota for {ALPHA}")

    platform.engine.start = refuse  # type: ignore[method-assign, assignment]
    run_id = platform.runs.start(
        get_template("ad-pack"), {"brief": EXAMPLE_BRIEF}, scope=MINE, run_id="run-1"
    )
    assert platform.runs.wait(30)
    run = _get(client, f"{RUNS}/{run_id}")
    assert (run["status"], run["workflow"], run["steps"]) == ("failed", None, [])
    assert run["error"] == "no quota for [REDACTED]" and not run["can_resume"]


def test_a_run_that_could_not_start_is_gone_after_its_delete(
    client: TestClient, platform: Platform
) -> None:
    """It has no record: its error in the server is all there is of it."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise QuotaExhaustedError("no quota")

    platform.engine.start = refuse  # type: ignore[method-assign, assignment]
    run_id = platform.runs.start(
        get_template("ad-pack"), {"brief": EXAMPLE_BRIEF}, scope=MINE, run_id="run-1"
    )
    assert platform.runs.wait(30)
    url = f"{RUNS}/{run_id}"
    assert _get(client, url)["can_delete"]

    assert client.delete(url, headers=A).status_code == 204
    _error(client.get(url, headers=A), 404, "not_found")


def test_kinds_have_a_name_for_people() -> None:
    assert (title_of(AUDIENCE_KIND), title_of(ADS_KIND)) == ("Audience research", "Ads")
    assert title_of("plugin.price_list@2") == "Plugin: price list"
