"""The critic never judges with the model that wrote the text while another one is set up."""

from __future__ import annotations

import json
from typing import Any

import pytest

from campaign_forge.config import AgentRoute, Settings
from campaign_forge.domain import ReviewResult
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import QuotaExhaustedError
from campaign_forge.orchestration import RunResult, WorkflowEngine, default_registry, get_template
from campaign_forge.providers import (
    CompletionRequest,
    FakeProvider,
    ModelClass,
    ProviderRouter,
    same_model,
)

from .agent_helpers import BRIEF

QWEN = "qwen/qwen3.8-27b"
GPT_OSS = "openai/gpt-oss-120b"
WRITER, CRITIC = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"
KEYS = dict.fromkeys(("groq_api_key", "gemini_api_key", "mistral_api_key"), "k" * 24)


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **{**KEYS, **values})  # type: ignore[call-arg]


def _run(settings: Settings, **providers: FakeProvider) -> RunResult:
    """An ad pack (reviewed copy, reviewed ads) at providers that answer from a script."""
    fakes = {
        name: providers.get(name) or FakeProvider(offline_responder, name=name)
        for name in ("groq", "gemini", "mistral", "fake")
    }
    engine = WorkflowEngine(default_registry(), ProviderRouter(settings, providers=dict(fakes)))
    return engine.start(get_template("ad-pack"), {"brief": BRIEF})


def _models(result: RunResult, step: str) -> tuple[str | None, str | None, ReviewResult]:
    """Who wrote the text of a step, who judged it, and the review."""
    state = result.record.steps[step]
    text = result.record.artifacts[str(state.artifact_id)]
    review = result.record.artifacts[str(state.review_artifact_id)]
    return text.produced_by.model, review.produced_by.model, review.as_model(ReviewResult)


def test_the_same_model_has_one_name_at_every_provider() -> None:
    assert same_model("openai/gpt-oss-120b", "gpt-oss-120b")
    assert same_model("@cf/openai/gpt-oss-120b", "OpenAI/GPT-OSS-120B")
    assert not same_model("gemini-3.5-flash", "gemini-3.5-flash-lite")
    assert not same_model(None, None) and not same_model("x", None)


@pytest.mark.parametrize(
    "provider, written, judged",
    [
        # Short copy and long ads have different writers at Groq, so also different critics.
        ("groq", {"copy": QWEN, "ads": GPT_OSS}, {"copy": GPT_OSS, "ads": QWEN}),
        ("gemini", {"copy": WRITER, "ads": WRITER}, {"copy": CRITIC, "ads": CRITIC}),
    ],
)
def test_every_text_is_judged_by_another_model(
    provider: str, written: dict[str, str], judged: dict[str, str]
) -> None:
    result = _run(_settings(provider=provider))
    for step in ("copy", "ads"):
        writer, critic, review = _models(result, step)
        assert (writer, critic) == (written[step], judged[step])
        assert not review.same_model
        assert not any("judged by" in note for note in result.record.steps[step].notes)


def test_a_fallback_in_the_middle_of_a_run_does_not_judge_its_own_text() -> None:
    """Gemini is at its limit from the copy on: Groq writes it, and Groq judges it too."""

    def responder(request: CompletionRequest) -> str:
        if request.metadata["agent"] in ("audience_research", "positioning"):
            return offline_responder(request)
        raise QuotaExhaustedError("Gemini: quota exhausted.", provider="gemini")

    result = _run(
        _settings(provider="gemini", fallback_providers="groq"),
        gemini=FakeProvider(responder, name="gemini"),
    )
    assert result.ok
    writer, critic, review = _models(result, "copy")
    assert (writer, critic) == (QWEN, GPT_OSS) and not review.same_model
    writer, critic, review = _models(result, "ads")
    assert (writer, critic) == (GPT_OSS, QWEN) and not review.same_model


@pytest.mark.parametrize(
    "settings",
    [
        {"provider": "groq", "model": QWEN},  # one model for everything, chosen by the user
        {"provider": "groq", "provider_models": {"groq": QWEN}},
        {"provider": "mistral", "provider_models": {"mistral": "small-1"}},
        {"provider": "groq", "agent_overrides": {"critic": AgentRoute(model=QWEN)}},
    ],
)
def test_the_record_says_when_the_writer_had_to_judge(settings: dict[str, Any]) -> None:
    result = _run(_settings(**settings))
    writer, critic, review = _models(result, "copy")
    assert writer == critic and review.same_model
    assert "also judged it" in review.to_markdown()
    notes = result.record.steps["copy"].notes
    assert any(f"judged by the model that wrote the text ({writer})" in note for note in notes)


def test_a_simulated_review_has_no_such_note() -> None:
    writer, critic, review = _models(_run(_settings(provider="fake")), "copy")
    assert writer == critic == "fake-model" and not review.same_model


def test_the_other_model_must_be_able_to_answer_in_full() -> None:
    router = ProviderRouter(_settings(provider="groq"))
    small = ModelClass.SMALL
    assert router.resolve("critic", model_class=small, avoid_model=QWEN).model == GPT_OSS
    assert router.resolve("critic", model_class=small, avoid_model=GPT_OSS).model == QWEN
    # Only gpt-oss-120b can write 1,500 tokens at once, so it stays, and the record says so.
    long_answer = router.resolve(
        "critic", model_class=small, output_tokens=1500, avoid_model=GPT_OSS
    )
    assert long_answer.model == GPT_OSS


def test_a_review_from_before_this_field_still_opens() -> None:
    old = json.dumps({"score": 0.75, "summary": "Solid.", "issues": ["x"], "instructions": "y"})
    review = ReviewResult.model_validate_json(old)
    assert review.score == 0.75 and review.same_model is False
