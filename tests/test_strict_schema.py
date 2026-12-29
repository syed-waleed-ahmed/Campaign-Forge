"""The schema a provider enforces: which contract has one, what is in it, and the way back."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace
from typing import Any, Literal

import openai
import pytest
from pydantic import BaseModel, Field

from campaign_forge.agents.library import LIBRARY_AGENTS
from campaign_forge.agents.library.common import StructuredAgent
from campaign_forge.agents.schemas import BRIEF_KIND, BudgetedPlan, MarketingPlan
from campaign_forge.config import Settings
from campaign_forge.domain.brief import Budget
from campaign_forge.domain.sources import SOURCES_KIND
from campaign_forge.exceptions import ProviderBadRequestError
from campaign_forge.orchestration.factory import simulated_engine
from campaign_forge.orchestration.planner import PlanProposal
from campaign_forge.orchestration.templates import BUILTIN_TEMPLATES
from campaign_forge.providers import (
    BUILTIN_PROFILES,
    CompletionRequest,
    FakeProvider,
    OpenAICompatibleProvider,
    ProviderRouter,
    run_structured,
)
from campaign_forge.providers.strict_schema import strict_schema

from .agent_helpers import BRIEF, PERFORMANCE_CSV, sources_of
from .sdk_http import http as httpx

QWEN = "qwen/qwen3.8-27b"

#: Which way each contract takes at a model that can enforce a schema. A new contract gets a
#: line here, so that nobody changes the way of one without seeing it. "json" means plain
#: JSON mode: the contract has something that a strict schema cannot say.
WAYS = {
    "AdPack": "schema",
    "ArticleOutline": "schema",
    "AssistantReply": "json",  # code checks its proposals one by one
    "AudienceResearch": "schema",
    "BudgetedPlan": "schema",
    "ChecklistVerdict": "schema",
    "CompetitorResearch": "schema",
    "CoreCopy": "schema",
    "CroRecommendations": "schema",
    "EmailSequence": "schema",
    "ExperimentPlan": "schema",
    "FactCheckVerdicts": "schema",
    "FunnelPlan": "schema",
    "GrowthBacklog": "schema",
    "KeywordPlan": "schema",
    "LandingPage": "schema",
    "MarketResearch": "schema",
    "MarketingPlan": "schema",
    "ModelSafetyFlags": "schema",
    "OptionsAnswer": "json",  # an option has the shape of the part that it is for
    "PartAnswer": "json",  # so has the new text of a part
    "PerformanceNarrative": "schema",
    "PlanProposal": "schema",
    "Positioning": "schema",
    "ProductDescriptions": "schema",
    "RepurposedContent": "schema",
    "ResearchPlan": "schema",
    "SeoContentPlan": "schema",
    "SeoRecommendations": "schema",
    "SocialCalendar": "schema",
    "ToneVerdict": "schema",
    "VisualConcepts": "schema",
    "WrittenProfile": "schema",
}


# --------------------------------------------------------------------------- #
# The contracts of the project
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def contracts() -> dict[str, type[BaseModel]]:
    """Every contract that a workflow, the planner, an agent of the library or a person who
    asks for something makes necessary."""
    from campaign_forge.agents.library.options import OptionsAnswer
    from campaign_forge.agents.library.refine import PartAnswer
    from campaign_forge.domain.assistant import AssistantReply

    asked = (PlanProposal, PartAnswer, OptionsAnswer, AssistantReply)
    found: dict[str, type[BaseModel]] = {m.__name__: m for m in (*asked, *_output_models())}
    for info in BUILTIN_TEMPLATES.values():
        engine = simulated_engine()
        definition = info.build()
        documents = sources_of(("results.csv", PERFORMANCE_CSV))
        # The plan has another contract when the brief has a budget.
        brief = BRIEF.model_copy(update={"budget": Budget(amount=5000, currency="EUR")})
        inputs: dict[str, Any] = {
            name: brief if kind == BRIEF_KIND else documents
            for name, kind in {**definition.inputs, **definition.optional_inputs}.items()
            if kind in (BRIEF_KIND, SOURCES_KIND)
        }
        assert engine.start(definition, inputs).ok, info.id
        fake = engine.router.provider("fake")
        assert isinstance(fake, FakeProvider)
        found |= {r.contract.__name__: r.contract for r in fake.requests if r.contract}
    return found


def _structured_agents() -> list[type[StructuredAgent]]:
    return [a for a in LIBRARY_AGENTS if issubclass(a, StructuredAgent)]


def _output_models() -> list[type[BaseModel]]:
    return [agent.output_model for agent in _structured_agents() if hasattr(agent, "output_model")]


def test_the_way_of_every_contract_is_known(contracts: dict[str, type[BaseModel]]) -> None:
    ways = {name: "schema" if strict_schema(c) else "json" for name, c in contracts.items()}
    assert ways == WAYS, "a contract is new, gone, or takes another way: correct WAYS"


def test_a_schema_has_only_what_both_providers_document(
    contracts: dict[str, type[BaseModel]],
) -> None:
    def check(node: Any) -> None:
        assert set(node) <= {
            "type", "properties", "required", "additionalProperties", "items", "enum"
        }  # fmt: skip
        if node["type"] == "object":
            assert node["additionalProperties"] is False
            assert node["required"] == list(node["properties"])
            for field in node["properties"].values():
                check(field)
        if node["type"] == "array":
            check(node["items"])

    for contract in contracts.values():
        if schema := strict_schema(contract):
            check(schema)
            assert len(json.dumps(schema)) < 2500, contract.__name__


def _keys(node: Any, path: str = "") -> set[str]:
    """The paths of all keys in a schema, or in the example of an answer."""
    if isinstance(node, list):
        return set().union(*(_keys(item, path) for item in node))
    if not isinstance(node, dict):
        return set()
    if node.get("type") == "array":
        return _keys(node["items"], path)
    fields = node["properties"] if node.get("type") == "object" else node
    if "type" in node and node["type"] != "object":
        return set()
    return {f"{path}{key}" for key in fields}.union(
        *(_keys(value, f"{path}{key}.") for key, value in fields.items())
    )


@pytest.mark.parametrize(
    "agent",
    [a for a in _structured_agents() if hasattr(a, "shape")],
    ids=lambda agent: agent.spec.id,
)
def test_the_schema_asks_for_the_keys_that_the_prompt_shows(agent: Any) -> None:
    """A field that code fills would make the model write something that is thrown away."""
    for given in ({}, {"budget": Budget(amount=5000, currency="EUR")}):
        contract, shape = agent().contract(given)
        schema = strict_schema(contract)
        assert schema is not None
        asked, shown = _keys(schema), _keys(json.loads(shape))
        assert shown <= asked
        # The example leaves out where a finding can come from, when that is always the same.
        findings = {"statement", "basis", "evidence_ids"}
        assert {key for key in asked - shown if key.rpartition(".")[2] not in findings} == set()


def test_only_a_plan_with_a_budget_is_asked_to_divide_one() -> None:
    plain, budgeted = (strict_schema(plan) for plan in (MarketingPlan, BudgetedPlan))
    assert _keys(budgeted) - _keys(plain) == {"channels.budget_weight"}


# --------------------------------------------------------------------------- #
# The transformation
# --------------------------------------------------------------------------- #
class _Part(BaseModel):
    name: str = Field(min_length=2, max_length=5, pattern="a.*")
    kind: Literal["one", "two"] = "one"
    note: Literal["x"] | None = None


class _Whole(BaseModel):
    """Has all that a strict schema can say."""

    parts: list[_Part] = Field(min_length=1, max_length=3)
    count: int = Field(ge=1, le=5)
    share: float | None = None
    done: bool = False


def test_optional_fields_become_required_and_may_be_null() -> None:
    part = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["one", "two"]},
            "note": {"type": ["string", "null"], "enum": ["x", None]},
        },
        "required": ["name", "kind", "note"],
        "additionalProperties": False,
    }
    assert strict_schema(_Whole) == {
        "type": "object",
        "properties": {
            "parts": {"type": "array", "items": part},
            "count": {"type": "integer"},
            "share": {"type": ["number", "null"]},
            "done": {"type": "boolean"},
        },
        "required": ["parts", "count", "share", "done"],
        "additionalProperties": False,
    }


class _Tree(BaseModel):
    children: list[_Tree] = []


class _FreeKeys(BaseModel):
    scores: dict[str, int]


class _Union(BaseModel):
    value: str | int


class _Anything(BaseModel):
    value: Any


class _Numbers(BaseModel):
    size: Literal[1, 2]


class _Extra(BaseModel, extra="allow"):
    name: str


class _Nothing(BaseModel):
    pass


@pytest.mark.parametrize(
    "contract", [_Tree, _FreeKeys, _Union, _Anything, _Numbers, _Extra, _Nothing]
)
def test_a_contract_without_a_strict_form_stays_in_json_mode(contract: type[BaseModel]) -> None:
    assert strict_schema(contract) is None


# --------------------------------------------------------------------------- #
# The provider
# --------------------------------------------------------------------------- #
class _Short(BaseModel):
    name: str = Field(max_length=5)


GOOD = '{"name": "Ada"}'


def _refusal(message: str, status: int = 400) -> openai.APIStatusError:
    kinds = {400: openai.BadRequestError, 404: openai.NotFoundError}
    kinds[422] = openai.UnprocessableEntityError
    request = httpx.Request("POST", "https://api.example.test")
    return kinds[status](message, response=httpx.Response(status, request=request), body=None)


def _provider(*answers: Any, name: str = "groq", **options: Any) -> tuple[Any, list[Any]]:
    """A provider that answers from a script, and the ``response_format`` of each call."""
    script, formats = list(answers), []

    def create(**kwargs: Any) -> Any:
        formats.append(kwargs.get("response_format", {}).get("type"))
        answer = script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        choice = SimpleNamespace(message=SimpleNamespace(content=answer), finish_reason="stop")
        return SimpleNamespace(choices=[choice], usage=None, model=kwargs["model"])

    client: Any = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    profile = BUILTIN_PROFILES[name]
    model = profile.default_model or "a-model"
    return OpenAICompatibleProvider(profile, model=model, client=client, **options), formats


def _ask(provider: Any, contract: type[BaseModel] = _Short, **options: Any) -> Any:
    request = CompletionRequest.from_prompts("s", "u", json_mode=True, **options)
    return provider.complete(request.model_copy(update={"contract": contract}))


@pytest.mark.parametrize("name", ["groq", "gemini"])
def test_the_default_models_enforce_the_schema(name: str) -> None:
    provider, formats = _provider(GOOD, name=name)
    assert _ask(provider).schema_enforced
    assert formats == ["json_schema"]
    profile = BUILTIN_PROFILES[name]
    assert set(profile.model_aliases.values()) <= set(profile.strict_schema_models)


@pytest.mark.parametrize(
    "name, contract, options",
    [
        ("mistral", _Short, {}),  # its schema support is not verified
        ("groq", _FreeKeys, {}),
        ("groq", _Short, {"strict": False}),
    ],
)
def test_everything_else_is_plain_json(
    name: str, contract: type[BaseModel], options: dict[str, Any]
) -> None:
    provider, formats = _provider(GOOD, name=name, **options)
    assert not _ask(provider, contract).schema_enforced
    assert formats == ["json_object"]


def test_another_model_of_the_provider_is_asked_for_plain_json() -> None:
    provider, formats = _provider(GOOD)
    _ask(provider, model="llama-3.3-70b-versatile")
    assert formats == ["json_object"]


@pytest.mark.parametrize("status", [400, 422])
def test_a_refused_schema_falls_back_to_json_and_is_not_sent_again(status: int) -> None:
    provider, formats = _provider(_refusal("schema is too complex", status), GOOD, GOOD, GOOD)
    first = _ask(provider)
    assert first.text == GOOD and first.attempts == 2 and not first.schema_enforced
    _ask(provider)
    _ask(provider, _Whole)  # another contract has its own schema
    assert formats == ["json_schema", "json_object", "json_object", "json_schema"]


def test_a_model_that_missed_the_schema_once_gets_it_again() -> None:
    provider, formats = _provider(_refusal("json_validate_failed: no match"), GOOD, GOOD)
    assert not _ask(provider).schema_enforced
    assert _ask(provider).schema_enforced
    assert formats == ["json_schema", "json_object", "json_schema"]


def test_a_request_that_is_wrong_without_the_schema_too_blames_nothing_on_it() -> None:
    provider, formats = _provider(_refusal("bad input"), _refusal("bad input"), GOOD)
    with pytest.raises(ProviderBadRequestError, match="bad input"):
        _ask(provider)
    assert _ask(provider).schema_enforced
    assert formats == ["json_schema", "json_object", "json_schema"]


@pytest.mark.parametrize(
    "error", [_refusal("Request too large for model"), _refusal("no such model", 404)]
)
def test_other_refusals_are_not_repeated(error: Exception) -> None:
    provider, formats = _provider(error)
    with pytest.raises(ProviderBadRequestError):
        _ask(provider)
    assert formats == ["json_schema"]


def test_an_overloaded_provider_is_asked_again_with_the_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    request = httpx.Request("POST", "https://api.example.test")
    busy = openai.InternalServerError(
        "busy", response=httpx.Response(503, request=request), body=None
    )
    provider, formats = _provider(busy, GOOD)
    assert _ask(provider).schema_enforced
    assert formats == ["json_schema", "json_schema"]


# --------------------------------------------------------------------------- #
# The whole way
# --------------------------------------------------------------------------- #
def test_pydantic_still_checks_what_the_schema_leaves_out() -> None:
    provider, formats = _provider('{"name": "Ada Lovelace"}', GOOD)
    result = run_structured(provider.complete, CompletionRequest.from_prompts("s", "u"), _Short)
    assert result.value.name == "Ada" and result.repairs == 1
    assert formats == ["json_schema", "json_schema"]


@pytest.mark.parametrize("strict", [True, False])
def test_the_setting_reaches_the_provider(strict: bool) -> None:
    settings = Settings(_env_file=None, groq_api_key="k" * 24, strict_schema=strict)  # type: ignore[call-arg]
    provider = ProviderRouter(settings).provider("groq")
    assert isinstance(provider, OpenAICompatibleProvider)
    request = CompletionRequest.from_prompts("s", "u").model_copy(update={"contract": _Short})
    assert (provider._enforceable(request, QWEN) is not None) is strict


def test_the_contract_is_not_part_of_a_stored_request() -> None:
    request = CompletionRequest.from_prompts("s", "u").model_copy(update={"contract": _Short})
    assert "contract" not in request.model_dump(mode="json")
