"""An answer that Groq keeps back: its tokens ran out, or it is not valid JSON.

``data/groq_json_errors.json`` has the errors as Groq sent them on 2026-12-29, when
``openai/gpt-oss-120b`` reviewed a text with 700 tokens for its reasoning and its answer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from openai import OpenAI
from pydantic import BaseModel

from campaign_forge.agents.library import CriticAgent
from campaign_forge.agents.schemas import BRIEF_KIND, CORE_COPY_KIND
from campaign_forge.config import Settings
from campaign_forge.core import EventType, RunContext
from campaign_forge.domain import Artifact, ProducedBy, ReviewResult
from campaign_forge.exceptions import InvalidJsonError, TruncatedResponseError
from campaign_forge.orchestration import default_registry
from campaign_forge.providers import CompletionRequest, OpenAICompatibleProvider, ProviderRouter
from campaign_forge.providers.profiles import GROQ, ProviderProfile

from .agent_helpers import BRIEF, artifact, offline_answer
from .sdk_http import http as httpx

ERRORS: dict[str, Any] = json.loads(
    (Path(__file__).parent / "data" / "groq_json_errors.json").read_text(encoding="utf-8")
)
CUT = ["nothing_written", "cut_after_five_answers", "cut_after_three_answers"]
WARNING = EventType.WARNING
QWEN, GPT_OSS = "qwen/qwen3.8-27b", "openai/gpt-oss-120b"
REVIEW = json.dumps(
    {
        "answers": [
            {"question": n, "quote": "", "reason": "", "answer": "yes"} for n in range(1, 7)
        ],
        "instructions": "",
    }
)


class _Contract(BaseModel):
    name: str


def _groq(*answers: str) -> tuple[OpenAICompatibleProvider, list[dict[str, Any]]]:
    """Groq behind the real SDK: each answer is the name of an error, or a text."""
    script, sent = list(answers), []

    def handle(request: Any) -> Any:
        body = json.loads(request.content)
        sent.append(body)
        answer = script.pop(0)
        if answer in ERRORS:
            return httpx.Response(400, json=ERRORS[answer])
        message = {"role": "assistant", "content": answer}
        usage = {"prompt_tokens": 900, "completion_tokens": 600, "total_tokens": 1500}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        kind = {"id": "1", "object": "chat.completion", "created": 1, "model": body["model"]}
        return httpx.Response(200, json={**kind, "choices": [choice], "usage": usage})

    http_client = httpx.Client(transport=httpx.MockTransport(handle))
    client = OpenAI(
        api_key="k" * 24, base_url=GROQ.base_url, max_retries=0, http_client=http_client
    )
    return OpenAICompatibleProvider(GROQ, model=QWEN, client=client), sent


def _context(provider: OpenAICompatibleProvider) -> RunContext:
    settings = Settings(_env_file=None, provider="groq", groq_api_key="k" * 24)  # type: ignore[call-arg]
    return RunContext.create(ProviderRouter(settings, providers={"groq": provider}))


def _review(ctx: RunContext, writer: str = QWEN) -> Artifact:
    text = artifact(CORE_COPY_KIND, offline_answer("copywriter"))
    text = text.model_copy(update={"produced_by": ProducedBy(agent_id="copywriter", model=writer)})
    return CriticAgent().run({"subject": text, "brief": artifact(BRIEF_KIND, BRIEF)}, ctx).artifact


def _formats(sent: list[dict[str, Any]]) -> list[str]:
    return [body["response_format"]["type"] for body in sent]


def _request(**options: Any) -> CompletionRequest:
    request = CompletionRequest.from_prompts("s", "u", json_mode=True, **options)
    return request.model_copy(update={"contract": _Contract})


# --------------------------------------------------------------------------- #
# What the errors mean
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("error", CUT)
def test_an_answer_whose_tokens_ran_out_is_not_a_refused_schema(error: str) -> None:
    provider, sent = _groq(error)
    with pytest.raises(TruncatedResponseError) as caught:
        provider.complete(_request(model=GPT_OSS))
    assert _formats(sent) == ["json_schema"]  # plain JSON with the same limit would be cut too
    assert "answers" not in str(caught.value)  # the text of the model is not in the error


def test_an_answer_that_is_not_json_is_asked_for_without_the_schema() -> None:
    provider, sent = _groq("invalid_json", '{"name": "Ada"}', '{"name": "Ada"}')
    response = provider.complete(_request(model=GPT_OSS))
    assert _formats(sent) == ["json_schema", "json_object"]
    assert not response.usage.complete  # nobody said what the first answer cost
    assert provider.complete(_request(model=GPT_OSS)).schema_enforced  # the next one has it again

    provider, sent = _groq("invalid_json", "invalid_json")
    with pytest.raises(InvalidJsonError, match="did not write valid JSON"):
        provider.complete(_request(model=GPT_OSS))
    assert len(sent) == 2


# --------------------------------------------------------------------------- #
# The review that failed
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("error", CUT)
def test_a_cut_review_is_asked_for_once_more_with_more_room(error: str) -> None:
    provider, sent = _groq(error, REVIEW)
    ctx = _context(provider)
    assert _review(ctx).as_model(ReviewResult).score == 1.0
    assert [body["model"] for body in sent] == [GPT_OSS, GPT_OSS]
    assert _formats(sent) == ["json_schema", "json_schema"]
    assert [body["max_tokens"] for body in sent] == [1500, 1850]
    assert "cut off at the length limit" in sent[1]["messages"][-1]["content"]
    used = ctx.budget.snapshot()
    assert used.llm_calls == 2 and used.repairs == 1
    assert used.usage.total_tokens == 1500 and not used.usage.complete


def test_a_review_that_is_not_json_twice_gets_one_more_try() -> None:
    """The order of 2026-12-29: refused with the schema, and refused again without it."""
    provider, sent = _groq("invalid_json", "invalid_json", REVIEW)
    ctx = _context(provider)
    warnings: list[str] = []
    ctx.events.subscribe(lambda e: warnings.append(e.message) if e.type is WARNING else None)
    assert _review(ctx).as_model(ReviewResult).score == 1.0
    assert _formats(sent) == ["json_schema", "json_object", "json_schema"]
    assert "was not valid JSON" in sent[2]["messages"][-1]["content"]
    assert warnings == ["critic: answer was not valid JSON; asking once for a concise version"]


def test_a_review_that_is_cut_twice_fails_after_two_requests() -> None:
    provider, sent = _groq("nothing_written", "cut_after_five_answers")
    with pytest.raises(TruncatedResponseError):
        _review(_context(provider))
    assert len(sent) == 2


# --------------------------------------------------------------------------- #
# Room for the answer
# --------------------------------------------------------------------------- #
def test_only_a_model_that_reasons_gets_room_for_it() -> None:
    provider, sent = _groq(REVIEW, REVIEW)
    _review(_context(provider), writer=GPT_OSS)
    _review(_context(provider), writer=QWEN)
    assert [(body["model"], body["max_tokens"]) for body in sent] == [(QWEN, 700), (GPT_OSS, 1500)]


def test_a_second_try_stays_below_the_limit_of_the_model() -> None:
    provider, sent = _groq("{}")
    provider.complete(_request(model=QWEN, max_tokens=700).model_copy(update={"extra_tokens": 350}))
    assert sent[0]["max_tokens"] == 1000


@pytest.mark.parametrize("prompt, limit", [(3_000, 2300), (18_000, 1998), (21_000, 1500)])
def test_the_extra_room_never_makes_a_request_too_large(prompt: int, limit: int) -> None:
    """Groq refuses a request to gpt-oss with more than 8,000 tokens, prompt and answer."""
    provider, sent = _groq("{}")
    messages = CompletionRequest.from_prompts("system", "u" * prompt).messages
    provider.complete(CompletionRequest(messages=messages, model=GPT_OSS, max_tokens=1500))
    assert sent[0]["max_tokens"] == limit


def test_every_agent_fits_into_one_request_with_its_reasoning() -> None:
    """The longest prompt of the samples leaves the critic and the reporter their full room."""
    from .prompt_digests import prompts

    for name in ("critic", "campaign_reporter"):
        longest = max(len(text.encode()) // 3 for text in prompts()[name].texts.values())
        answer = default_registry().spec(name).limits.max_tokens
        needed = longest + answer + GROQ.reasoning_tokens_for(GPT_OSS)
        assert needed <= (GROQ.request_cap_for(GPT_OSS) or 0)


def test_a_profile_without_the_table_changes_nothing() -> None:
    profile = ProviderProfile(
        name="x", display_name="X", base_url="https://x.test", free_tier=True, data_use_notice="-"
    )
    assert profile.reasoning_tokens_for(GPT_OSS) == 0 and profile.request_cap_for(GPT_OSS) is None
