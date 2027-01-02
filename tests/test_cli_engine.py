"""Tests for the workflow commands of the CLI, with a scripted provider."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge import cli, cli_bench, cli_runs
from campaign_forge.config import Settings
from campaign_forge.domain.scope import Scope
from campaign_forge.exceptions import QuotaExhaustedError, RunStateError
from campaign_forge.orchestration import (
    JsonFileRunStore,
    WorkflowEngine,
    classic_campaign,
    default_registry,
)
from campaign_forge.orchestration.factory import simulated_engine
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter
from campaign_forge.services import Platform
from campaign_forge.services.locks import RunLocks

from .conftest import ART_PAYLOAD, COPY_PAYLOAD, MANAGER_TEXT, RESEARCH_TEXT

SCRIPT = {
    "legacy.research": RESEARCH_TEXT,
    "legacy.copywriter": json.dumps(COPY_PAYLOAD),
    "legacy.art_director": json.dumps(ART_PAYLOAD),
    "legacy.manager": MANAGER_TEXT,
}
BRIEF = {
    "product_name": "EcoSip",
    "product_description": "Insulated bottle.",
    "target_audience": "hikers",
    "goal": "sales",
    "tone": "fun",
    "channels": ["email"],
}


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Patch the CLI engine factory: scripted fake provider, runs stored under tmp_path."""
    state: dict[str, Any] = {"quota": False, "store": tmp_path / "runs"}

    def responder(request: CompletionRequest) -> str:
        agent = request.metadata["agent"]
        if agent == "legacy.copywriter" and "meanwhile" in state:
            state["meanwhile"]()
        if state["quota"] and agent == "legacy.copywriter":
            raise QuotaExhaustedError("tokens per day", resume_after=60.0)
        return SCRIPT[agent]

    def factory(settings: Settings) -> WorkflowEngine:
        router = ProviderRouter(
            Settings(_env_file=None, provider="fake"),  # type: ignore[call-arg]
            providers={"fake": FakeProvider(responder)},
        )
        return WorkflowEngine(default_registry(), router, store=JsonFileRunStore(state["store"]))

    monkeypatch.setattr(cli_runs, "build_engine", factory)
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps(BRIEF), encoding="utf-8")
    state["brief"] = brief
    return state


def _json(capsys: pytest.CaptureFixture[str]) -> Any:
    return json.loads(capsys.readouterr().out)


def test_agents_and_workflows_listing(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["agents", "list", "--json"]) == 0
    assert {a["id"] for a in _json(capsys)} >= {"legacy.research", "legacy.manager"}
    assert cli.main(["agents", "list"]) == 0
    assert "legacy.copywriter" in capsys.readouterr().out
    assert cli.main(["workflows", "list", "--json"]) == 0
    ids = {w["id"] for w in _json(capsys)}
    assert {"full-campaign", "classic-campaign", "ad-pack"} <= ids
    assert cli.main(["workflows", "list"]) == 0
    assert "classic-campaign" in capsys.readouterr().out
    assert cli.main(["workflows", "show", "classic-campaign"]) == 0
    assert _json(capsys)["steps"][0]["id"] == "research"


def test_agents_list_shows_optional_inputs_in_brackets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("COLUMNS", "400")  # wide enough to keep each agent on one line
    assert cli.main(["agents", "list"]) == 0
    lines = capsys.readouterr().out.splitlines()
    for spec in default_registry().specs():
        inputs = ", ".join(i.name if i.required else f"[{i.name}]" for i in spec.inputs)
        assert any(spec.id in line and inputs in line for line in lines), spec.id


def test_workflow_validation_from_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "good.json"
    good.write_text(classic_campaign().model_dump_json(), encoding="utf-8")
    assert cli.main(["workflows", "validate", str(good)]) == 0
    assert "Valid" in capsys.readouterr().out
    bad_data = json.loads(classic_campaign().model_dump_json())
    bad_data["steps"][0]["agent"] = "ghost"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(bad_data), encoding="utf-8")
    assert cli.main(["workflows", "validate", str(bad)]) == 2
    assert "unknown agent" in capsys.readouterr().out


def test_execute_then_inspect(env: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 0
    out = capsys.readouterr().out
    assert "Final brief" in out and "completed" in out
    assert cli.main(["runs", "list", "--json"]) == 0
    [summary] = _json(capsys)
    assert summary["status"] == "completed" and summary["llm_calls"] == 4
    assert cli.main(["runs", "show", summary["run_id"], "--json"]) == 0
    shown = _json(capsys)
    assert shown["outputs"]["final_brief"]["text"] == MANAGER_TEXT
    assert cli.main(["runs", "list"]) == 0
    assert summary["run_id"] in capsys.readouterr().out
    assert cli.main(["runs", "show", "run-missing"]) == 1


def test_execute_requires_exactly_one_brief(env: dict[str, Any], tmp_path: Path) -> None:
    many = tmp_path / "many.json"
    many.write_text(json.dumps([BRIEF, BRIEF]), encoding="utf-8")
    assert cli.main(["execute", "classic-campaign", "--brief", str(many)]) == 2


def test_pause_resume_and_cancel(env: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    env["quota"] = True
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 3
    out = capsys.readouterr().out
    assert "Resume with" in out and "60s" in out
    assert cli.main(["runs", "list", "--json"]) == 0
    run_id = _json(capsys)[0]["run_id"]
    env["quota"] = False
    assert cli.main(["runs", "resume", run_id, "--json"]) == 0
    assert _json(capsys)["status"] == "completed"

    env["quota"] = True
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 3
    capsys.readouterr()
    assert cli.main(["runs", "list", "--json"]) == 0
    paused = next(r for r in _json(capsys) if r["status"] == "paused")
    assert cli.main(["runs", "cancel", paused["run_id"]]) == 0
    assert "cancelled" in capsys.readouterr().out


def test_approval_flow(
    env: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = json.loads(classic_campaign().model_dump_json())
    data["steps"][1]["approval"] = True  # pause after the copy step
    flow = tmp_path / "approval.json"
    flow.write_text(json.dumps(data), encoding="utf-8")
    assert cli.main(["execute", str(flow), "--brief", str(env["brief"])]) == 3
    assert "Approve with" in capsys.readouterr().out
    assert cli.main(["runs", "list", "--json"]) == 0
    run_id = _json(capsys)[0]["run_id"]
    assert cli.main(["runs", "approve", run_id, "copy", "--comment", "ok"]) == 0
    capsys.readouterr()

    assert cli.main(["execute", str(flow), "--brief", str(env["brief"])]) == 3
    capsys.readouterr()
    assert cli.main(["runs", "list", "--json"]) == 0
    waiting = next(r for r in _json(capsys) if r["status"] == "waiting_for_approval")
    assert cli.main(["runs", "approve", waiting["run_id"], "copy", "--reject"]) == 1


def test_fake_provider_mode_runs_the_full_campaign_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CF_PROVIDER=fake gives a key-free, clearly labeled simulated run (no patched factory)."""
    monkeypatch.setenv("CF_PROVIDER", "fake")
    monkeypatch.setenv("CF_RUNS_DIR", str(tmp_path / "runs"))
    from campaign_forge.config import get_settings

    get_settings.cache_clear()
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps(BRIEF), encoding="utf-8")
    try:
        code = cli.main(["execute", "full-campaign", "--brief", str(brief)])
    finally:
        get_settings.cache_clear()
    out = capsys.readouterr().out
    assert code == 0
    assert "SIMULATED" in out and "Final brief" in out


def test_runs_in_sqlite_are_said_to_be_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CF_PROVIDER", "fake")
    monkeypatch.setenv("CF_RUN_STORE", "sqlite")
    monkeypatch.setenv("CF_MEMORY_DB", "store.db")
    monkeypatch.chdir(tmp_path)
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps(BRIEF), encoding="utf-8")
    assert cli.main(["execute", "ad-pack", "--brief", str(brief)]) == 0
    assert "Checkpoint: store.db" in capsys.readouterr().out
    assert cli.main(["runs", "list"]) == 0
    assert "Runs in store.db" in capsys.readouterr().out


def test_a_console_that_cannot_encode_the_brief_does_not_crash(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Windows writes redirected output as cp1252, which has no non-breaking hyphen (U+2011).
    hyphen = chr(0x2011)  # built in code: the source stays ASCII
    monkeypatch.setitem(SCRIPT, "legacy.manager", f"{MANAGER_TEXT}\n\nTrail{hyphen}ready.")
    raw = io.BytesIO()
    narrow = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", narrow)
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 0
    narrow.flush()
    assert b"Trail?ready" in raw.getvalue()


def test_the_planner_chooses_the_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CF_PROVIDER", "fake")  # the offline responder answers the planner
    monkeypatch.setenv("CF_RUNS_DIR", str(tmp_path / "runs"))
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps(BRIEF), encoding="utf-8")

    assert cli.main(["plan", "--brief", str(brief), "--json"]) == 0
    plan = _json(capsys)
    assert (plan["workflow"], plan["planner"]) == ("full-campaign", "llm")
    assert "report" in plan["steps"] and plan["skipped"] == []
    assert cli.main(["plan", "--brief", str(brief), "--rules", "--json"]) == 0
    assert _json(capsys)["planner"] == "rules"
    assert cli.main(["plan", "--brief", str(brief)]) == 0
    assert "execute auto" in capsys.readouterr().out

    assert cli.main(["execute", "auto", "--brief", str(brief)]) == 0
    out = capsys.readouterr().out
    assert "Plan (llm): full-campaign" in out and "Status: completed" in out
    assert cli.main(["execute", "auto", "--brief", str(brief), "--json"]) == 0
    assert _json(capsys)["status"] == "completed"


# --------------------------------------------------------------------------- #
# One program for a run (ADR-082)
# --------------------------------------------------------------------------- #
ME = Scope.local()


@pytest.fixture
def server(env: dict[str, Any], tmp_path: Path) -> Iterator[Platform]:
    """A server on the data of the command line."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="fake",
        memory_db=tmp_path / "memory" / "campaign_forge.db",
        runs_dir=env["store"],
    )
    platform = Platform(settings)
    yield platform
    platform.close()


def _locks(server: Platform) -> RunLocks:
    return RunLocks.beside(server.settings.memory_db)


def _run_id(server: Platform) -> str:
    (run,) = server.engine.list_summaries(scope=ME).runs
    return run.run_id


def _refusal(action: Callable[[], object]) -> str:
    try:
        action()
    except RunStateError as exc:
        return str(exc)
    return "not refused"


def test_a_server_leaves_a_run_to_the_command_line_that_executes_it(
    env: dict[str, Any], server: Platform, capsys: pytest.CaptureFixture[str]
) -> None:
    """Before, its record could be deleted or resumed in the app while the command line worked."""
    seen: list[Any] = []

    def look() -> None:
        run_id = _run_id(server)
        report = server.run_views.report(ME, run_id)
        seen.append((report.status, report.running, report.elsewhere, report.can_delete))
        seen.append(_refusal(lambda: server.delete_run(ME, run_id)))
        seen.append(_refusal(lambda: server.resume(ME, run_id)))
        seen.append(_refusal(lambda: server.cancel(ME, run_id)))

    env["meanwhile"] = look
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 0
    refused = f"Run {_run_id(server)} is executing in another process on the same data."
    assert seen[0] == ("running", True, True, False)
    assert [text.startswith(refused) for text in seen[1:]] == [True] * 3, seen

    report = server.run_views.report(ME, _run_id(server))
    assert (report.status, report.running, report.elsewhere) == ("completed", False, False)
    server.delete_run(ME, report.run_id)
    assert server.engine.list_summaries(scope=ME).runs == []
    assert list(_folder(server).iterdir()) == []  # no lock stays behind


def _folder(server: Platform) -> Path:
    path = server.settings.memory_db
    return path.with_name(f"{path.name}.running")


@pytest.mark.parametrize("command", ["resume", "approve", "cancel"])
def test_the_command_line_leaves_a_run_to_the_server_that_executes_it(
    env: dict[str, Any], server: Platform, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    env["quota"] = True
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 3
    run_id = _run_id(server)
    (record,) = Path(env["store"]).rglob(f"{run_id}.json")
    before = record.read_bytes()
    capsys.readouterr()

    args = ["runs", command, run_id, *(["copy"] if command == "approve" else [])]
    with _locks(server).hold(run_id):  # as the server does while it executes the run
        assert cli.main(args) == 1
    assert "is executing in another process" in " ".join(capsys.readouterr().out.split())
    assert record.read_bytes() == before

    env["quota"] = False
    if command != "approve":  # no step of this run waits for an approval
        assert cli.main(args) == 0


def test_a_resume_and_a_wait_for_the_provider_hold_the_run_too(
    env: dict[str, Any], server: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[bool] = []
    env["meanwhile"] = lambda: held.append(_locks(server).held(_run_id(server)))
    env["quota"] = True
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 3
    assert not _locks(server).held(_run_id(server))  # a run that waits belongs to nobody
    env["quota"] = False
    assert cli.main(["runs", "resume", _run_id(server)]) == 0
    assert held == [True, True]


def test_a_run_that_waits_for_the_provider_is_listed_as_running(
    env: dict[str, Any], server: Platform
) -> None:
    """`--auto-resume` holds a paused run until it goes on. The list and the page agree."""
    env["quota"] = True
    assert cli.main(["execute", "classic-campaign", "--brief", str(env["brief"])]) == 3
    run_id = _run_id(server)

    def listed() -> tuple[str, int]:
        (line,) = server.run_views.page(ME, limit=10).lines
        return line.status, server.run_views.page(ME, limit=10, status="paused").total

    assert listed() == ("paused", 1)
    with _locks(server).hold(run_id):
        assert listed() == ("running", 0)
        assert server.run_views.report(ME, run_id).status == "running"
    assert listed() == ("paused", 1)


def test_an_unknown_run_gets_no_lock(
    env: dict[str, Any], server: Platform, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for typed in ("run-missing", "../../outside"):
        for command in ("resume", "cancel"):
            assert cli.main(["runs", command, typed]) != 0
    assert list(tmp_path.rglob("*.lock")) == [] and not _folder(server).exists()


def test_a_live_benchmark_holds_its_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its runs are in the same store, so a server lists them as well."""
    memory_db = tmp_path / "memory" / "campaign_forge.db"
    locks = RunLocks.beside(memory_db)
    held: set[bool] = set()

    def factory(settings: Settings) -> WorkflowEngine:
        engine = simulated_engine()
        engine.events.subscribe(lambda event: held.add(locks.held(event.run_id)))
        return engine

    monkeypatch.setattr(cli_bench, "build_engine", factory)
    assert cli.main(["bench", "ad-pack", "--only", "baseline-ecommerce"]) == 0
    assert held == {True} and not locks.any_held()
