"""The run service: runs in threads and their errors, one request at a time for a run, no key."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import openai
import pytest

from campaign_forge.config import Settings, isolated_settings
from campaign_forge.domain.scope import Scope
from campaign_forge.evaluation.offline import OfflineSearch
from campaign_forge.exceptions import CampaignForgeError, RateLimitedError, RunStateError
from campaign_forge.logging_config import configure_logging
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.orchestration import (
    InMemoryRunStore,
    RunStatus,
    WorkflowEngine,
    default_registry,
    get_template,
)
from campaign_forge.providers import FakeProvider, ProviderRouter
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.providers.openai_compat import OpenAICompatibleProvider
from campaign_forge.services import runs as runs_module
from campaign_forge.services.runs import RunService
from campaign_forge.tools import ToolBox

from .agent_helpers import EXAMPLE_BRIEF
from .orchestration_helpers import make_agent, make_engine, step, topic, workflow
from .sdk_http import http as httpx

LOCAL = Scope.local()
KEY = "gsk_" + "A1b2C3d4" * 6


@pytest.fixture
def memory(tmp_path: Path) -> Iterator[SqliteMemoryStore]:
    with SqliteMemoryStore(tmp_path / "memory.db") as store:
        yield store


# --------------------------------------------------------------------------- #
# Runs in threads, and runs that finish before the call returns
# --------------------------------------------------------------------------- #
def test_background_runs_report_progress_and_errors(memory: SqliteMemoryStore) -> None:
    engine, _ = make_engine(make_agent("a"))
    service = RunService(engine, memory, background=True)
    flow = workflow(step("a", "a"))
    run_id = service.start(flow, topic(), scope=LOCAL)
    assert service.wait(30) and not service.is_running(run_id, scope=LOCAL)
    record = service.record(run_id, scope=LOCAL)
    assert record is not None and record.status is RunStatus.COMPLETED
    assert service.error(run_id, scope=LOCAL) is None
    assert [d.ref for d in memory.list_documents(LOCAL)] == [run_id]  # remembered from the thread

    gate = threading.Event()

    def stuck(*args: Any, **kwargs: Any) -> Any:
        gate.wait(5)
        raise CampaignForgeError("provider exploded")

    engine.start = stuck  # type: ignore[method-assign]
    failing = service.start(flow, topic(), scope=LOCAL)
    assert service.is_running(failing, scope=LOCAL)
    gate.set()
    assert service.wait(30)
    assert service.error(failing, scope=LOCAL) == "provider exploded"
    assert service.record(failing, scope=LOCAL) is None

    def crash(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("bug")

    engine.start = crash  # type: ignore[method-assign]
    crashed = service.start(flow, topic(), scope=LOCAL)
    assert service.wait(30)
    assert service.error(crashed, scope=LOCAL) == "Unexpected RuntimeError: bug"


def test_a_service_without_threads_approves_rejects_cancels_and_resumes(tmp_path: Path) -> None:
    engine, _ = make_engine(make_agent("a"), make_agent("b"))
    with SqliteMemoryStore(tmp_path / "first.db") as memory:
        service = RunService(engine, memory, background=False)
        gated = workflow(step("a", "a"), step("b", "b", after=("a",), approval=True))
        run_id = service.start(gated, topic(), scope=LOCAL)
        record = service.record(run_id, scope=LOCAL)
        assert record is not None and record.status is RunStatus.WAITING_FOR_APPROVAL
        service.approve(run_id, "b", scope=LOCAL, approved=True, comment="fine")
        approved = service.record(run_id, scope=LOCAL)
        assert approved is not None and approved.status is RunStatus.COMPLETED

        rejected_id = service.start(gated, topic(), scope=LOCAL)
        service.approve(rejected_id, "b", scope=LOCAL, approved=False)
        rejected = service.record(rejected_id, scope=LOCAL)
        assert rejected is not None and rejected.status is RunStatus.CANCELLED

        waiting_id = service.start(gated, topic(), scope=LOCAL)
        assert service.cancel(waiting_id, scope=LOCAL).status is RunStatus.CANCELLED

    flaky = FakeProvider("ok", failures=[RateLimitedError("slow", retry_after=1.0)])
    engine, _ = make_engine(make_agent("a"), provider=flaky)
    with SqliteMemoryStore(tmp_path / "second.db") as memory:
        service = RunService(engine, memory, background=False, history=False)
        run_id = service.start(workflow(step("a", "a")), topic(), scope=LOCAL)
        paused = service.record(run_id, scope=LOCAL)
        assert paused is not None and paused.status is RunStatus.PAUSED
        service.resume(run_id, scope=LOCAL)
        resumed = service.record(run_id, scope=LOCAL)
        assert resumed is not None and resumed.status is RunStatus.COMPLETED
        assert memory.list_documents(LOCAL) == []  # history turned off


# --------------------------------------------------------------------------- #
# One request at a time for a run
# --------------------------------------------------------------------------- #
def test_two_requests_at_once_start_a_run_only_once(
    memory: SqliteMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SlowToStart(threading.Thread):
        def start(self) -> None:
            time.sleep(0.2)
            super().start()

    engine, _ = make_engine(make_agent("a"))
    service = RunService(engine, memory, background=True)
    gate = threading.Event()
    outcomes: list[str] = []

    def work() -> Any:
        gate.wait(60)
        raise RunStateError("over")

    def request() -> None:
        try:
            service._dispatch("run-1", LOCAL, work)
            outcomes.append("started")
        except Exception as exc:  # the type is what the test is about
            outcomes.append(type(exc).__name__)

    requests = [threading.Thread(target=request) for _ in range(2)]
    monkeypatch.setattr(runs_module.threading, "Thread", SlowToStart)
    for thread in requests:
        thread.start()
    for thread in requests:
        thread.join(10)
    gate.set()
    assert sorted(outcomes) == ["RunStateError", "started"]
    assert service.wait(30)


def test_a_running_run_cannot_be_resumed_or_lost(memory: SqliteMemoryStore) -> None:
    gate = threading.Event()
    entered = threading.Event()

    def blocked(request: CompletionRequest) -> str:
        entered.set()
        gate.wait(60)
        return "ok"

    engine, _ = make_engine(make_agent("a"), provider=FakeProvider(blocked))
    service = RunService(engine, memory, background=True)
    run_id = service.start(workflow(step("a", "a")), topic(), scope=LOCAL)
    try:
        assert entered.wait(60)
        with pytest.raises(RunStateError, match="executing"):
            service.resume(run_id, scope=LOCAL)
        assert service.is_running(run_id, scope=LOCAL)
        assert service.error(run_id, scope=LOCAL) is None
    finally:
        gate.set()
    assert service.wait(30)
    record = service.record(run_id, scope=LOCAL)
    assert record is not None and record.status is RunStatus.COMPLETED


# --------------------------------------------------------------------------- #
# No key in logs, errors, run records or memory
# --------------------------------------------------------------------------- #
def _status_error(message: str) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(401, request=request)
    return openai.AuthenticationError(message, response=response, body=None)


def _failing_engine(settings: Settings, error: Exception) -> WorkflowEngine:
    """An engine on the real OpenAI-compatible provider, whose HTTP client fails."""

    def create(**_: Any) -> Any:
        raise error

    def factory(profile: Any, route: Any) -> OpenAICompatibleProvider:
        completions = SimpleNamespace(create=create)
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        return OpenAICompatibleProvider(
            profile,
            model=route.model,
            api_key=settings.secret("groq_api_key"),
            max_retries=0,
            client=client,  # type: ignore[arg-type]
        )

    router = ProviderRouter(settings, factory=factory)
    return WorkflowEngine(
        default_registry(), router, store=InMemoryRunStore(), tools=ToolBox([OfflineSearch()])
    )


@pytest.mark.parametrize(
    "error",
    [
        _status_error(f"Invalid API Key: {KEY}"),
        RuntimeError(f"connection reset while sending {KEY}"),
    ],
    ids=["provider-echoes-the-key", "unexpected-error-with-the-key"],
)
def test_no_key_reaches_logs_errors_records_or_memory(
    error: Exception, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("DEBUG")
    settings = isolated_settings(provider="groq", groq_api_key=KEY)
    engine = _failing_engine(settings, error)
    with SqliteMemoryStore(secrets=settings.secret_values()) as memory:
        service = RunService(engine, memory, background=True, secrets=settings.secret_values())
        run_id = service.start(get_template("ad-pack"), {"brief": EXAMPLE_BRIEF}, scope=LOCAL)
        assert service.wait(30)
        record = service.record(run_id, scope=LOCAL)
        surfaces = [
            service.error(run_id, scope=LOCAL) or "",
            capsys.readouterr().err,
            repr(settings),
            json.dumps([d.text for d in memory.list_documents(LOCAL)]),
        ]
        if record is not None:
            assert record.status is not RunStatus.COMPLETED
            surfaces.append(record.model_dump_json())
    assert any("[REDACTED]" in s for s in surfaces), "the error was reported, redacted"
    for surface in surfaces:
        assert KEY not in surface
