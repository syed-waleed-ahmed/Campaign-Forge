"""Request ids and logs: in both formats, with nothing secret in them (ADR-063)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.request_log import configure_server_logs
from campaign_forge.config import Settings
from campaign_forge.core.events import Event, EventType
from campaign_forge.logging_config import (
    configure_logging,
    current_log_context,
    get_logger,
    log_context,
)
from campaign_forge.orchestration.factory import build_engine
from campaign_forge.orchestration.run_log import model_call_fields
from campaign_forge.orchestration.templates import get_template
from campaign_forge.services import Platform
from campaign_forge.ui.views import EXAMPLE_BRIEF

KEY = "key-alpha-0123456789"
A = {"X-API-Key": KEY}
SECRET = 'a "quoted" \\ secret-value'
RUN = {"brief": json.loads(EXAMPLE_BRIEF.model_dump_json()), "workflow": "ad-pack"}


@pytest.fixture(autouse=True)
def _logging_as_before() -> Iterator[None]:
    names = ("campaign_forge", "uvicorn.error", "uvicorn.access")
    loggers = [logging.getLogger(name) for name in names]
    before = [(x, x.level, x.propagate, x.handlers[:], x.filters[:]) for x in loggers]
    yield
    for logger, level, propagate, handlers, filters in before:
        logger.setLevel(level)
        logger.propagate = propagate
        logger.handlers, logger.filters = handlers, filters


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": KEY,
        **overrides,
    }
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path, log_format="json"))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    app = create_app(platform.settings, platform=platform)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


# --------------------------------------------------------------------------- #
# Request ids
# --------------------------------------------------------------------------- #
def test_every_answer_has_an_id_of_its_own(client: TestClient) -> None:
    answers = [
        client.get("/health"),
        client.get("/api/v1/agents", headers=A),
        client.get("/api/v1/agents", headers={**A, "X-Request-ID": "from-the-client"}),
    ]
    ids = [answer.headers["X-Request-ID"] for answer in answers]
    assert len(set(ids)) == 3 and all(len(i) == 32 and i.isalnum() for i in ids)


def test_an_error_names_the_id_in_its_body(client: TestClient, platform: Platform) -> None:
    platform.providers = lambda: 1 / 0  # type: ignore[method-assign, assignment, return-value]
    answers = {
        401: client.get("/api/v1/agents"),  # from the gate, before any route
        404: client.get("/api/v2/campaigns/none", headers=A),
        422: client.post("/api/v2/campaigns", json={}, headers=A),
        500: client.get("/api/v1/providers", headers=A),  # nothing expected it
    }
    for status, answer in answers.items():
        assert answer.status_code == status
        assert answer.json()["error"]["request_id"] == answer.headers["X-Request-ID"]
        assert len(answer.headers["X-Request-ID"]) == 32


def test_the_log_lines_of_a_request_have_its_id(
    client: TestClient, platform: Platform, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_server_logs(platform.settings)
    platform.providers = lambda: 1 / 0  # type: ignore[method-assign, assignment, return-value]
    failed = client.get("/api/v1/providers?key=in-the-query", headers=A)
    client.get("/health")
    lines = _lines(capsys)
    assert [line["message"] for line in lines] == [
        "GET /api/v1/providers 500",
        "Unhandled ZeroDivisionError on GET /api/v1/providers",
    ]
    assert {line["request_id"] for line in lines} == {failed.headers["X-Request-ID"]}
    assert lines[0]["http.request.method"] == "GET"
    assert lines[0]["http.response.status_code"] == 500
    assert lines[0]["duration_s"] >= 0
    assert "in-the-query" not in json.dumps(lines) and KEY not in json.dumps(lines)


def test_a_run_can_be_traced_from_the_request_to_its_model_calls(
    client: TestClient, platform: Platform, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_server_logs(platform.settings)
    started = client.post("/api/v1/campaigns", json=RUN, headers=A)
    assert platform.runs.wait(30)
    lines = _lines(capsys)
    run_id = started.json()["id"]
    (begun,) = (line for line in lines if line.get("event") == "run_started")
    assert begun["request_id"] == started.headers["X-Request-ID"] and begun["run_id"] == run_id
    calls = [line for line in lines if line.get("event") == "llm_call_finished"]
    record = platform.execution(platform.runs._owners[run_id], run_id).record
    assert record is not None and len(calls) == record.llm_calls > 0
    for call in calls:
        assert (call["run_id"], call["gen_ai.provider.name"]) == (run_id, "fake")
        # A step runs in a thread of its own, and after the request was answered.
        assert call["request_id"] == started.headers["X-Request-ID"]
        assert call["gen_ai.operation.name"] == "chat" and call["gen_ai.agent.id"]
        assert call["step_id"] in record.steps
        assert call["retries"] == 0 and call["duration_s"] >= 0
        assert call["gen_ai.usage.input_tokens"] > 0 and call["gen_ai.usage.output_tokens"] > 0
    # The product is in every prompt and the brand of the fake answers in every text.
    assert EXAMPLE_BRIEF.product_name not in json.dumps(lines)


def test_after_an_approval_a_run_has_the_id_of_that_request(
    client: TestClient, platform: Platform, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_server_logs(platform.settings)
    workflow = json.loads(get_template("ad-pack").model_dump_json())
    workflow["id"] = "gated-ads"
    next(step for step in workflow["steps"] if step["id"] == "copy")["approval"] = True
    assert client.post("/api/v1/workflows", json=workflow, headers=A).status_code == 201
    run = {"brief": RUN["brief"]}
    started = client.post("/api/v1/workflows/gated-ads/run", json=run, headers=A)
    assert platform.runs.wait(30)
    approve = f"/api/v1/executions/{started.json()['id']}/approve"
    approved = client.post(approve, json={"step_id": "copy"}, headers=A)
    assert approved.status_code == 202 and platform.runs.wait(30)
    calls = [line for line in _lines(capsys) if line.get("event") == "llm_call_finished"]
    ids = [answer.headers["X-Request-ID"] for answer in (started, approved)]
    assert list(dict.fromkeys(call["request_id"] for call in calls)) == ids


def test_a_call_of_the_assistant_is_logged_without_the_question(
    client: TestClient, platform: Platform, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_server_logs(platform.settings)
    brief = {"product_name": "Glowcap"}
    body = {"name": "Summer", "workflow": "email-sequence", "brief": brief}
    campaign = client.post("/api/v2/campaigns", json=body, headers=A).json()
    url = f"/api/v2/campaigns/{campaign['id']}/assistant/messages"
    asked = client.post(url, json={"question": "Is Glowcap ready?"}, headers=A)
    assert asked.status_code == 202 and platform.assistant.runs.wait(30)
    lines = _lines(capsys)
    (begun,) = (line for line in lines if line.get("event") == "run_started")
    assert begun["request_id"] == asked.headers["X-Request-ID"]
    (call,) = (line for line in lines if line.get("event") == "llm_call_finished")
    assert (call["gen_ai.agent.id"], call["run_id"]) == ("campaign_assistant", begun["run_id"])
    assert call["request_id"] == begun["request_id"]
    assert "Glowcap" not in json.dumps(lines)


# --------------------------------------------------------------------------- #
# Formats
# --------------------------------------------------------------------------- #
def _fail() -> None:
    try:
        raise RuntimeError(f"refused {SECRET} and gsk_{'x' * 30}")
    except RuntimeError:
        get_logger("test").exception("call with %s failed", SECRET, extra={"fields": {"n": SECRET}})


def test_json_logs_hide_a_secret_in_every_field(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", secrets=[SECRET], log_format="json")
    with log_context(run_id=f"run {SECRET}"):
        _fail()
    captured = capsys.readouterr()
    assert captured.out == ""
    (line,) = captured.err.splitlines()  # also the traceback is in one line
    entry = json.loads(line)
    assert "secret-value" not in line and "gsk_x" not in line
    assert entry["message"] == "call with [REDACTED] failed"
    assert (entry["n"], entry["run_id"]) == ("[REDACTED]", "run [REDACTED]")
    assert entry["exception.type"] == "RuntimeError"
    assert "RuntimeError: refused [REDACTED] and [REDACTED]" in entry["exception.stacktrace"]
    assert (entry["level"], entry["logger"]) == ("ERROR", "campaign_forge.test")
    assert entry["timestamp"].endswith("+00:00")


def test_text_logs_hide_a_secret_in_a_traceback_and_name_the_request(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO", secrets=[SECRET])
    with log_context(request_id="abc"):
        _fail()
    get_logger("test").info("nothing to hide")
    text = " ".join(capsys.readouterr().err.split())  # rich wraps the lines
    assert "secret-value" not in text and "gsk_x" not in text
    assert "call with [REDACTED] failed [request abc] Traceback" in text
    assert "RuntimeError: refused [REDACTED] and [REDACTED]" in text
    assert text.endswith("nothing to hide")


def test_the_format_can_change_and_a_line_is_written_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for log_format in ("text", "json", "json"):
        configure_logging("INFO", log_format=log_format)  # type: ignore[arg-type]
    get_logger("test").info("once")
    assert [entry["message"] for entry in _lines(capsys)] == ["once"]


def test_a_line_that_cannot_be_written_breaks_nothing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Odd:
        def __str__(self) -> str:
            raise ValueError("no text")

    monkeypatch.setattr(logging, "raiseExceptions", False)
    configure_logging("INFO", log_format="json")
    get_logger("test").info("first", extra={"fields": {"odd": Odd()}})
    get_logger("test").info("second")
    assert [entry["message"] for entry in _lines(capsys)] == ["second"]


def test_the_context_ends_with_the_block() -> None:
    with log_context(run_id="r1"), log_context(step_id="s1"):
        assert current_log_context() == {"run_id": "r1", "step_id": "s1"}
    assert "run_id" not in current_log_context()


@pytest.mark.parametrize("log_format", ["text", "json"])
def test_the_logs_of_the_web_server_are_redacted_too(
    tmp_path: Path, log_format: str, capsys: pytest.CaptureFixture[str]
) -> None:
    server = logging.getLogger("uvicorn.error")
    stream = logging.StreamHandler()
    server.handlers, server.propagate = [stream], False
    access = logging.getLogger("uvicorn.access")
    access.handlers = [logging.NullHandler()]
    configure_server_logs(_settings(tmp_path, log_format=log_format))
    try:
        raise RuntimeError(f"the server saw {KEY}")
    except RuntimeError as exc:
        server.error("Exception in ASGI application", exc_info=exc)
    text = capsys.readouterr().err
    assert KEY not in text and "the server saw [REDACTED]" in text
    # Its own line for each request would come twice.
    assert access.hasHandlers() is (log_format == "text")


def test_the_server_sets_up_its_logs_when_uvicorn_starts_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env file here
    monkeypatch.setenv("CF_PROVIDER", "fake")
    monkeypatch.setenv("CF_LOG_FORMAT", "json")
    with TestClient(create_app()):
        pass
    messages = [entry["message"] for entry in _lines(capsys)]
    assert any("CF_API_KEYS is not set" in message for message in messages)


# --------------------------------------------------------------------------- #
# Model calls
# --------------------------------------------------------------------------- #
def _call(**data: Any) -> Event:
    return Event(type=EventType.LLM_CALL_FINISHED, run_id="r1", step_id="copy", data=data)


def test_the_names_of_the_genai_conventions() -> None:
    call = _call(
        agent="copywriter",
        provider="gemini",
        model="m-1",
        prompt_tokens=12,
        completion_tokens=5,
        usage_complete=True,
        latency_s=1.5,
        attempts=3,
    )
    assert model_call_fields(call) == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "gcp.gemini",
        "gen_ai.response.model": "m-1",
        "gen_ai.agent.id": "copywriter",
        "gen_ai.usage.input_tokens": 12,
        "gen_ai.usage.output_tokens": 5,
        "duration_s": 1.5,
        "retries": 2,
    }


def test_unknown_values_are_left_out() -> None:
    unreported = _call(provider="groq", prompt_tokens=0, completion_tokens=0, usage_complete=False)
    assert model_call_fields(unreported) == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "groq",
    }
    assert model_call_fields(_call()) == {"gen_ai.operation.name": "chat"}


def test_the_events_of_a_run_are_quiet_in_text_and_problems_stand_out_in_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def publish(log_format: str) -> str:
        configure_logging("INFO", log_format=log_format)  # type: ignore[arg-type]
        events = build_engine(_settings(tmp_path, log_format=log_format)).events
        failed = {"status": "failed"}
        events.publish(Event(type=EventType.STEP_STARTED, run_id="r1", step_id="copy"))
        events.publish(Event(type=EventType.STEP_FINISHED, run_id="r1", message="x", data=failed))
        events.publish(Event(type=EventType.PROVIDER_FALLBACK, run_id="r1", message="other"))
        return capsys.readouterr().err

    assert publish("text") == ""  # the CLI shows its own progress
    entries = [json.loads(line) for line in publish("json").splitlines()]
    assert [entry["level"] for entry in entries] == ["INFO", "WARNING", "WARNING"]
    assert entries[1]["status"] == "failed" and "step_id" not in entries[1]
