"""A finished text is not lost because its critic gives no answer, and the run says so."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.core import EventType, RunContext
from campaign_forge.domain import Artifact
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    AgentError,
    CampaignForgeError,
    ConfigurationError,
    OutputParsingError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RateLimitedError,
    TruncatedResponseError,
)
from campaign_forge.orchestration import (
    Reuse,
    ReviewSpec,
    RunResult,
    RunStatus,
    StepStatus,
    WorkflowEngine,
    default_registry,
    get_template,
)
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter
from campaign_forge.services.lab import load_dataset, run_case

from .agent_helpers import BRIEF
from .orchestration_helpers import make_agent, make_critic, make_engine, step, topic, workflow

CUT = TruncatedResponseError("Model response was truncated.", provider="groq")


def _critic(*answers: float | CampaignForgeError) -> type:
    """A critic that gives scores and raises errors in this order."""
    script = list(answers)

    class _Critic(make_critic([0.0])):  # type: ignore[misc]
        def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> Any:
            answer = script.pop(0)
            if isinstance(answer, CampaignForgeError):
                raise answer
            return make_critic([answer])().run(inputs, ctx)

    return _Critic


def _run(
    critic: type,
    write: Callable[..., str] | None = None,
    *,
    approval: bool = False,
    settings: Settings | None = None,
) -> RunResult:
    texts = iter(["first", "second", "third"])
    writer = make_agent("writer", feedback=True, behaviour=write or (lambda *_: next(texts)))
    engine, _ = make_engine(writer, critic, settings=settings)
    review = ReviewSpec(critic="critic", threshold=0.8, max_revisions=1)
    return engine.start(workflow(step("w", "writer", review=review, approval=approval)), topic())


def _text(result: RunResult) -> str:
    return str(result.record.artifacts[str(result.record.steps["w"].artifact_id)].data["text"])


@pytest.mark.parametrize(
    "error",
    [
        CUT,
        ProviderUnavailableError("overloaded", provider="gemini"),
        OutputParsingError("critic", "no JSON"),
        AgentError("critic", "too many calls"),
    ],
)
def test_a_text_without_a_review_is_kept_and_marked(error: CampaignForgeError) -> None:
    result = _run(_critic(error))
    state = result.record.steps["w"]
    assert result.ok and state.status is StepStatus.SUCCEEDED and _text(result) == "first"
    assert state.review_score is None and state.review_artifact_id is None
    message = f"not reviewed, the critic gave no usable answer: {error}"
    assert state.notes == (message,) and state.detail == message and state.error is None
    warnings = [e.message for e in result.record.events if e.type is EventType.WARNING]
    assert warnings == [f"w: {message}"]


def test_a_text_that_waits_for_approval_is_marked_too() -> None:
    state = _run(_critic(CUT), approval=True).record.steps["w"]
    assert state.status is StepStatus.WAITING_FOR_APPROVAL
    assert state.detail and state.detail.startswith("not reviewed")


def test_a_revision_without_a_review_does_not_replace_the_version_that_has_one() -> None:
    result = _run(_critic(0.5, CUT))
    state = result.record.steps["w"]
    assert result.ok and _text(result) == "first"
    assert state.review_score == 0.5 and state.review_artifact_id in result.record.artifacts
    assert state.notes == (
        "kept the version that scored 0.50: revision 1 was not written or not reviewed: "
        "Model response was truncated.",
        "review score 0.50 is below 0.80 after 1 revision(s)",
    )


def test_a_revision_that_cannot_be_written_does_not_cost_the_first_version() -> None:
    def write(inputs: Mapping[str, Artifact], ctx: RunContext) -> str:
        if "feedback" in inputs:
            raise CUT
        return "first"

    result = _run(_critic(0.5), write)
    assert result.ok and _text(result) == "first"
    assert result.record.steps["w"].review_score == 0.5


def test_a_later_run_takes_the_text_over_and_still_says_that_it_was_not_reviewed() -> None:
    writer = make_agent("writer", feedback=True, behaviour=lambda *_: "first")
    review = ReviewSpec(critic="critic", threshold=0.8, max_revisions=1)
    flow = workflow(step("w", "writer", review=review))
    engine, _ = make_engine(writer, _critic(CUT, 0.9))
    first = engine.start(flow, topic()).record
    second = engine.start(flow, topic(), reuse=Reuse.of([first])).record
    third = engine.start(flow, topic(), reuse=Reuse.of([second])).record
    for record in (second, third):
        state = record.steps["w"]
        assert state.detail == f"taken over from {first.run_id}, not reviewed"
        assert state.review_score is None and state.notes == first.steps["w"].notes
    # Who asks for the text again gets one with a review.
    again = engine.start(flow, topic(), reuse=Reuse.of([third], only="w")).record.steps["w"]
    assert again.reused_from is None and again.review_score == 0.9 and again.detail is None


@pytest.mark.parametrize(
    "error, reason",
    [
        (QuotaExhaustedError("daily quota", provider="groq"), "quota exhausted"),
        (RateLimitedError("slow down", provider="groq"), "rate limited"),
    ],
)
def test_a_critic_at_its_limit_still_pauses_the_run(error: CampaignForgeError, reason: str) -> None:
    """The review is not lost, it is late: the run goes on with it later."""
    record = _run(_critic(error)).record
    assert record.status is RunStatus.PAUSED and record.status_reason == reason


def test_a_critic_that_is_set_up_wrongly_still_fails_the_step() -> None:
    """A person has to correct that. A note on every text would hide it."""
    result = _run(_critic(ConfigurationError("no model for the critic")))
    assert result.record.steps["w"].status is StepStatus.FAILED


def test_the_reason_is_short_and_has_no_key() -> None:
    key = "gsk_" + "a1B2" * 8
    settings = Settings(_env_file=None, provider="fake", groq_api_key=key)  # type: ignore[call-arg]
    error = AgentError("critic", f"key {key} " + "word " * 200)
    detail = _run(_critic(error), settings=settings).record.steps["w"].detail or ""
    assert key not in detail and len(detail) < 400


def test_a_whole_campaign_without_a_critic_finishes_and_the_lab_warns() -> None:
    def responder(request: CompletionRequest) -> str:
        if request.metadata["agent"] == "critic":
            raise CUT
        return offline_responder(request)

    settings = Settings(_env_file=None, provider="fake")  # type: ignore[call-arg]
    router = ProviderRouter(settings, providers={"fake": FakeProvider(responder)})
    engine = WorkflowEngine(default_registry(), router)
    result = engine.start(get_template("ad-pack"), {"brief": BRIEF})
    assert result.ok and {"copy", "ads"} <= set(result.record.outputs())

    case = next(c for c in load_dataset("corpus")[1] if c.id == "baseline-ecommerce")
    scored = run_case(engine, get_template("ad-pack"), case)
    assert scored.passed and scored.review_score is None
    missing = {c.name: c for c in scored.checks if c.name.endswith(".review")}
    assert {"copy.review", "ads.review"} <= set(missing)
    assert all(not c.passed and not c.critical for c in missing.values())
    assert "not reviewed" in missing["copy.review"].detail
