"""Finished steps that still hold: what agents declare, fingerprints, resuming and reusing."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.library import LIBRARY_AGENTS, CriticAgent
from campaign_forge.agents.schemas import BRIEF_KIND, CORE_COPY_KIND
from campaign_forge.agents.schemas.planning import WORKFLOW_OPTIONS_KIND, WorkflowOptions
from campaign_forge.config import AgentRoute, isolated_settings
from campaign_forge.core import AgentOutput, AgentSpec, InputSpec
from campaign_forge.core.agent import visible
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.domain.brief import Budget, Objective
from campaign_forge.evaluation.offline import OfflineSearch, offline_responder
from campaign_forge.exceptions import RateLimitedError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import (
    Reuse,
    ReviewSpec,
    RunRecord,
    RunStatus,
    SkipReason,
    StepStatus,
    WorkflowDefinition,
    WorkflowEngine,
    default_registry,
    fingerprint,
    get_template,
)
from campaign_forge.orchestration.reuse import SAME_WITHOUT_SOURCES, SAME_WORK_AS, reuse_key
from campaign_forge.providers import BUILTIN_PROFILES, FakeProvider, ModelClass, ProviderRouter
from campaign_forge.tools import ToolBox

from .agent_helpers import artifact, offline_answer, run_context, sources_of
from .orchestration_helpers import (
    INPUT_KIND,
    TEXT_KIND,
    Text,
    make_agent,
    make_critic,
    make_engine,
    step,
    topic,
    workflow,
)
from .prompt_digests import prompts
from .test_library_agents import NEEDS_DATA, _inputs_for

#: One value per field of the brief that can be found in a prompt.
MARKED: dict[str, Any] = {
    "product_name": "Marked Bottle",
    "product_description": "marked description",
    "target_audience": "marked audience",
    "goal": "marked goal",
    "tone": "marked tone",
    "channels": ["marked channel", "email"],
    "objective": "leads",
    "budget": {"amount": 4321, "currency": "CHF"},
    "duration_weeks": 7,
    "key_messages": ["marked message"],
    "exclusions": ["marked exclusion"],
    "language": "eu",
}
_STYLE = {"tone", "channels"}
_OPTIONS = {"objective", "budget", "duration_weeks", "key_messages", "exclusions", "language"}
_FOR_THE_PLAN = {"budget", "duration_weeks"}
#: The fields that an agent does not read, on purpose. The others are declared.
NOT_READ: dict[str, set[str]] = {
    "audience_research": _STYLE | _OPTIONS,
    "market_research": _STYLE | _OPTIONS,
    "competitor_research": _STYLE | _OPTIONS,
    "positioning": _STYLE | _FOR_THE_PLAN | {"objective", "language"},
    "keyword_research": _STYLE | _OPTIONS - {"language"},
    "seo_content_planner": _STYLE | _OPTIONS - {"exclusions", "language"},
    "marketing_strategist": {"tone", "key_messages", "exclusions", "language"},
    "funnel_strategist": {"tone"} | _OPTIONS - {"objective"},
    "growth_strategist": {"tone"} | _OPTIONS,
    "experiment_designer": {"tone"} | _OPTIONS,
    "copywriter": {"channels"} | _FOR_THE_PLAN,
    "ad_copy": _FOR_THE_PLAN,
    "social_media": {"budget"},
    "email_marketing": {"channels", "budget"},
    "brand_strategist": {"channels"} | _OPTIONS - {"language"},
    "landing_page": {"channels"} | _FOR_THE_PLAN,
    "product_description": {"channels", "objective"} | _FOR_THE_PLAN,
    "repurposer": {"channels", "objective"} | _FOR_THE_PLAN,
    "blog_writer": {"channels", "objective"} | _FOR_THE_PLAN,
    "art_director": _OPTIONS,
    "campaign_reporter": _OPTIONS,
    "performance_analyst": _OPTIONS,
    "critic": _FOR_THE_PLAN,
    "cro_advisor": set(MARKED),
    "option_writer": {"budget"},
    "planner": {"tone"} | _OPTIONS - {"objective"},
}
BRIEF_READERS = [a for a in LIBRARY_AGENTS if any(i.name == "brief" for i in a.spec.inputs)]
#: What each prompt of ``SAME_WITHOUT_SOURCES`` asked without a source in the version before it,
#: as digests of ``tests/prompt_digests.py``: ``plain`` has no tool, ``search`` has a search.
ASKED_WITHOUT_A_SOURCE: dict[str, dict[str, str]] = {
    "audience_research": {"plain": "99dad2ba32dc5475", "search": "361089505f97ee3f"},
    "market_research": {"plain": "94ad6e7e0b7c29f4", "search": "02fa0fa281453aa3"},
    "competitor_research": {"plain": "822a5bc30136ec8e", "search": "35b316aeb4d23598"},
    "keyword_research": {"plain": "37340f7f41f11a8e"},
    "blog_writer": {"plain": "4299d709427e9dcb"},
}


# --------------------------------------------------------------------------- #
# What agents declare
# --------------------------------------------------------------------------- #
def test_every_field_of_the_brief_is_read_or_left_out_on_purpose() -> None:
    fields = set(CampaignBrief.model_fields)
    assert set(MARKED) == fields, "give the new field a value in MARKED"
    for agent in BRIEF_READERS:
        (item,) = (i for i in agent.spec.inputs if i.name == "brief")
        assert item.fields is not None, f"{agent.spec.id} declares no fields of the brief"
        undecided = fields - set(item.fields) - NOT_READ.get(agent.spec.id, set())
        assert not undecided, (
            f"{agent.spec.id}: does it read {sorted(undecided)}? Declare it in "
            "agents/library/common.py, or list it in NOT_READ."
        )


@pytest.mark.parametrize(
    "agent",
    # What the option writer reads depends on the text: see tests/test_refine_agents.py.
    [a for a in BRIEF_READERS if a.spec.id != "option_writer"],
    ids=lambda a: a.spec.id,
)
def test_an_agent_reads_exactly_the_fields_that_it_declares(agent: type) -> None:
    """As in a run: with only the declared fields, and every one of them is in a prompt."""
    spec: AgentSpec = agent.spec  # type: ignore[attr-defined]
    brief = artifact(BRIEF_KIND, CampaignBrief(**MARKED))
    inputs = {**_inputs_for(agent), "brief": brief}
    if spec.id in NEEDS_DATA or spec.id == "critic":
        inputs |= _data_for(spec)
    ctx, fake = run_context()
    agent().run({**inputs, **visible(spec, inputs)}, ctx)
    prompts = "\n".join(m.content for r in fake.requests for m in r.messages)
    read = {name for name in MARKED if _line(name) in prompts}
    assert read == set(MARKED) - NOT_READ.get(spec.id, set())


def _line(name: str) -> str:
    """What a prompt says about one field of the marked brief."""
    return CampaignBrief.part({name: getattr(CampaignBrief(**MARKED), name)}).as_prompt_context()


def _data_for(spec: AgentSpec) -> dict[str, Artifact]:
    from .agent_helpers import PERFORMANCE_CSV, sources_of

    if spec.id == "critic":
        return {"subject": artifact(CORE_COPY_KIND, offline_answer("copywriter"))}
    if spec.id == "performance_analyst":
        return {"sources": sources_of(("ads.csv", PERFORMANCE_CSV))}
    if spec.id == "planner":
        return {"options": artifact(WORKFLOW_OPTIONS_KIND, WorkflowOptions())}
    return {}


def test_a_field_that_was_not_declared_cannot_be_read() -> None:
    brief = CampaignBrief.part({"product_name": "EcoSip", "channels": ["email"]})
    assert (brief.product_name, brief.channels) == ("EcoSip", ["email"])
    assert brief.as_prompt_context() == "- Product name: EcoSip\n- Channels: email"
    with pytest.raises(AttributeError, match="reads 'tone' of the brief without declaring it"):
        _ = brief.tone
    whole = CampaignBrief(**MARKED)
    assert CampaignBrief.part(dict(whole)).as_prompt_context() == whole.as_prompt_context()
    assert whole.as_prompt_context() == (
        "- Product name: Marked Bottle\n- Product description: marked description\n"
        "- Target audience: marked audience\n- Goal: marked goal\n- Tone: marked tone\n"
        "- Channels: marked channel, email\n- Main objective: Leads\n- Budget: CHF 4,321\n"
        "- Duration: 7 weeks\n- Key messages:\n  - marked message\n"
        "- Must not be said:\n  - marked exclusion\n- Language of the texts: Basque"
    )


def test_the_step_of_an_agent_that_reads_an_undeclared_field_fails() -> None:
    from campaign_forge.agents.library.common import brief_of

    declared = InputSpec(name="brief", kind=BRIEF_KIND, fields=("goal",))
    writer = make_agent("writer", inputs=(declared,), behaviour=lambda i, _: brief_of(i).tone)
    engine, _ = make_engine(writer)
    flow = workflow(
        step("write", "writer", inputs={"brief": "input:brief"}), inputs={"brief": BRIEF_KIND}
    )
    result = engine.start(flow, {"brief": CampaignBrief(**MARKED)})
    assert result.status is RunStatus.FAILED
    assert "reads 'tone' of the brief" in (result.record.steps["write"].error or "")


def test_a_critic_judges_with_what_the_writer_was_given() -> None:
    writer = default_registry().spec("copywriter")
    inputs = {"brief": artifact(BRIEF_KIND, CampaignBrief(**MARKED))}
    seen = visible(CriticAgent.spec, inputs, within=writer)
    assert set(seen["brief"].data) == set(MARKED) - NOT_READ["copywriter"]
    # One that declares nothing, such as a critic from a plugin, still gets everything.
    open_input = InputSpec(name="brief", kind=BRIEF_KIND)
    plugin = CriticAgent.spec.model_copy(update={"inputs": (open_input,)})
    assert visible(plugin, inputs, within=writer)["brief"].data == inputs["brief"].data


# --------------------------------------------------------------------------- #
# Fingerprints
# --------------------------------------------------------------------------- #
def _text(text: str) -> Artifact:
    return Artifact.from_model(INPUT_KIND, Text(text=text), produced_by=ProducedBy(agent_id="x"))


def test_a_fingerprint_is_about_what_the_inputs_say() -> None:
    one, two = InputSpec(name="a", kind=INPUT_KIND), InputSpec(name="b", kind=INPUT_KIND)
    spec: AgentSpec = make_agent("writer", inputs=(one, two)).spec  # type: ignore[attr-defined]
    write = step("write", "writer", inputs={"a": "input:a", "b": "input:b"})
    base = fingerprint(write, spec, {"a": _text("same")})
    assert base == fingerprint(write, spec, {"a": _text("same")})  # another id, the same words
    renamed = step("other", "writer", retries=2, optional=True, timeout_s=5)
    assert base == fingerprint(renamed, spec, {"a": _text("same")})
    critic: AgentSpec = make_critic([1.0]).spec  # type: ignore[attr-defined]
    reviewed = step("write", "writer", review=ReviewSpec(critic="critic"))
    different = [
        fingerprint(write, spec, {"a": _text("other")}),
        fingerprint(write, spec, {"b": _text("same")}),
        fingerprint(write, spec, {"a": _text("same"), "b": _text("same")}),
        fingerprint(write, spec.model_copy(update={"version": "2.0.0"}), {"a": _text("same")}),
        fingerprint(write, spec.model_copy(update={"prompt_version": "9"}), {"a": _text("same")}),
        fingerprint(step("write", "writer", approval=True), spec, {"a": _text("same")}),
        fingerprint(reviewed, spec, {"a": _text("same")}, critic),
        fingerprint(
            reviewed,
            spec,
            {"a": _text("same")},
            critic.model_copy(update={"prompt_version": "9"}),
        ),
    ]
    assert len({base, *different}) == len(different) + 1


# --------------------------------------------------------------------------- #
# A run that was saved before this change
# --------------------------------------------------------------------------- #
#: Written by the code of commit a3c944e: a full campaign that a rate limit paused after
#: 5 of its 10 steps and 6 answers.
OLD_RUN = Path(__file__).parent / "data" / "run-paused-before-reuse.json"


def _library_engine(
    responder: Any = offline_responder, **settings: Any
) -> tuple[WorkflowEngine, FakeProvider]:
    fake = FakeProvider(responder)
    router = ProviderRouter(isolated_settings(provider="fake", **settings))
    router.add_provider("fake", fake)
    tools = ToolBox([OfflineSearch()])
    return WorkflowEngine(default_registry(), router, tools=tools), fake


def test_a_run_saved_with_the_old_fingerprint_repeats_nothing() -> None:
    old = RunRecord.model_validate_json(OLD_RUN.read_text(encoding="utf-8"))
    assert old.status is RunStatus.PAUSED and old.fingerprint_format == 1
    done = {s.step_id: s.artifact_id for s in old.steps.values() if s.status.value == "succeeded"}
    assert set(done) == {"audience", "market", "positioning", "strategy", "copy"}
    engine, fake = _library_engine()
    engine.store.save(old)
    result = engine.resume(old.run_id)
    assert result.ok, result.record.status_reason
    asked = sorted(r.metadata["agent"] for r in fake.requests)
    assert asked == [
        "ad_copy",
        "art_director",
        "campaign_reporter",
        "critic",
        "email_marketing",
        "social_media",
    ]
    assert {sid: result.record.steps[sid].artifact_id for sid in done} == done


def test_the_list_of_same_work_is_about_the_prompts_of_today() -> None:
    """Its reason is gone when a prompt changes again: then remove the entry."""
    registry = default_registry()

    def today(name: str) -> str:
        """The version that a run without sources gets. An old run of a campaign had none."""
        version = registry.spec(name).prompt_version
        return SAME_WITHOUT_SOURCES.get((name, version), version)

    assert {(name, today(name)) for name, _ in SAME_WORK_AS} == set(SAME_WORK_AS)


def test_a_prompt_that_changed_only_for_sources_holds_without_one() -> None:
    """An entry is about the prompt of today: remove it when the prompt changes again."""
    registry = default_registry()
    given = {"brief": artifact(BRIEF_KIND, CAMPAIGN)}
    with_source = {**given, "sources": sources_of(("notes", "Cold water."))}
    for (name, version), before in SAME_WITHOUT_SOURCES.items():
        spec = registry.spec(name)
        assert spec.prompt_version == version, name
        older = spec.model_copy(update={"prompt_version": before})
        work = step("work", name)
        assert fingerprint(work, spec, given) == fingerprint(work, older, given), name
        assert fingerprint(work, spec, with_source) != fingerprint(work, older, with_source), name


def test_a_prompt_that_changed_only_for_sources_asks_the_same_without_one() -> None:
    """Its request without a source is the one of the version before, to the letter.

    A digest that differs says that the prompt changed again. Its version can still be the
    same (``--unreleased``), so nothing else notices: remove its entry from the list, and here.
    """
    assert set(ASKED_WITHOUT_A_SOURCE) == {name for name, _ in SAME_WITHOUT_SOURCES}
    for name, before in ASKED_WITHOUT_A_SOURCE.items():
        digests = json.loads(prompts()[name].as_file())["digests"]
        assert {scenario: digests.get(scenario) for scenario in before} == before, name


def test_an_old_run_does_repeat_what_changed() -> None:
    """Its fingerprints are still compared: here the brief is another one."""
    data = json.loads(OLD_RUN.read_text(encoding="utf-8"))
    data["inputs"]["brief"]["id"] = "art-000000000000"
    old = RunRecord.model_validate(data)
    engine, fake = _library_engine()
    engine.store.save(old)
    assert engine.resume(old.run_id).ok
    assert "copywriter" in {r.metadata["agent"] for r in fake.requests}


# --------------------------------------------------------------------------- #
# A new run with the results of earlier ones
# --------------------------------------------------------------------------- #
FULL = get_template("full-campaign")
CAMPAIGN = CampaignBrief(
    product_name="EcoSip Bottle",
    product_description="An insulated bottle that keeps drinks cold for 24 hours.",
    target_audience="hikers",
    goal="summer sales",
    tone="fresh",
    channels=["instagram", "email"],
)


def _states(record: RunRecord) -> dict[str, str]:
    """Each step in one word: what this run did about it."""
    return {
        s.step_id: "reused"
        if s.reused_from
        else s.skip_reason.value
        if s.skip_reason
        else s.status.value
        for s in record.steps.values()
    }


def _ran(record: RunRecord) -> set[str]:
    return {sid for sid, state in _states(record).items() if state == "succeeded"}


#: What a full campaign writes again when only its channels change.
AFTER_CHANNELS = {"strategy", "ads", "social", "visuals", "report"}
#: What it writes again when only the tone or the language of its texts changes.
AFTER_TONE = {"copy", "ads", "social", "email", "visuals", "report"}


@pytest.fixture(scope="module")
def first() -> RunRecord:
    """A finished full campaign: 14 model calls."""
    result = _library_engine()[0].start(FULL, {"brief": CAMPAIGN})
    assert result.ok and result.record.llm_calls == 14
    return result.record


@pytest.mark.parametrize(
    ("change", "calls", "ran"),
    [
        ({}, 0, set()),
        ({"tone": "calm"}, 8, AFTER_TONE),
        (
            {"channels": ["linkedin", "email"]},
            6,
            {"strategy", "ads", "social", "visuals", "report"},
        ),
        ({"channels": ["instagram"]}, 6, {"strategy", "ads", "social", "visuals", "report"}),
        *(
            ({name: "something else"}, 14, set(FULL.step_ids()) - {"brand_check"})
            for name in ("product_name", "product_description", "target_audience", "goal")
        ),
        ({"language": "it"}, 8, AFTER_TONE),
        ({"objective": Objective.LEADS}, 9, {"strategy", *AFTER_TONE}),
        ({"budget": Budget(amount=5000, currency="EUR")}, 2, {"strategy", "report"}),
        ({"duration_weeks": 3}, 4, {"strategy", "social", "email", "report"}),
        ({"key_messages": ["Made in Turin"]}, 10, {"positioning", "strategy", *AFTER_TONE}),
        ({"exclusions": ["cheap"]}, 10, {"positioning", "strategy", *AFTER_TONE}),
    ],
)
def test_a_changed_field_runs_exactly_the_steps_that_depend_on_it(
    first: RunRecord, change: dict[str, Any], calls: int, ran: set[str]
) -> None:
    engine, fake = _library_engine()
    brief = CAMPAIGN.model_copy(update=change)
    result = engine.start(FULL, {"brief": brief}, reuse=Reuse.of([first]))
    record = result.record
    assert result.ok, record.status_reason
    assert _ran(record) == ran
    assert record.llm_calls == fake.call_count == calls
    if not calls:
        assert record.usage.total_tokens == 0 and record.usage.complete
    for state in record.steps.values():
        if state.reused_from:
            assert (state.reused_from, state.attempts) == (first.run_id, 0)
            assert state.detail == f"taken over from {first.run_id}"
            assert record.artifacts[state.artifact_id or ""] is not None
    # What was not made here is marked, and the record is complete without the earlier one.
    steps = {name: record.output_step(name) for name in record.outputs()}
    assert set(record.outputs(own=True)) == {n for n, s in steps.items() if s and s.step_id in ran}
    assert RunRecord.model_validate_json(record.model_dump_json()) == record


def test_the_first_run_is_named_also_after_a_second_takeover(first: RunRecord) -> None:
    second = _library_engine()[0].start(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([first])).record
    third = _library_engine()[0].start(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([second])).record
    assert {s.reused_from for s in third.steps.values() if s.reused_from} == {first.run_id}


def test_without_reuse_every_step_runs_again(first: RunRecord) -> None:
    engine, fake = _library_engine()
    engine.store.save(first)
    assert engine.start(FULL, {"brief": CAMPAIGN}).ok and fake.call_count == 14


def _chain() -> tuple[WorkflowDefinition, type, type]:
    maker = make_agent("maker", inputs=(InputSpec(name="topic", kind=INPUT_KIND),))
    reader = make_agent("reader", inputs=(InputSpec(name="text", kind=TEXT_KIND),))
    flow = workflow(
        step("make", "maker", inputs={"topic": "input:topic"}),
        step("read", "reader", inputs={"text": "step:make"}),
        outputs={"text": "step:make", "end": "step:read"},
    )
    return flow, maker, reader


def test_a_step_after_one_that_runs_is_never_taken_over() -> None:
    """Also when the new answer is the same by chance: the plan has counted the step."""
    flow, maker, reader = _chain()
    engine, _ = make_engine(maker, reader)
    before = engine.start(flow, topic("one")).record
    after = engine.start(flow, topic("two"), reuse=Reuse.of([before])).record
    assert after.resolve("step:make").data == before.resolve("step:make").data  # type: ignore[union-attr]
    assert _states(after) == {"make": "succeeded", "read": "succeeded"}


def test_the_newest_result_wins_and_stopped_runs_count_too() -> None:
    flow, maker, reader = _chain()
    engine, _ = make_engine(maker, reader, provider=FakeProvider("old"))
    old = engine.start(flow, topic()).record
    broken = FakeProvider(lambda r: _limit() if r.metadata["agent"] == "reader" else "new")
    engine, _ = make_engine(maker, reader, provider=broken)
    paused = engine.start(flow, topic()).record
    assert paused.status is RunStatus.PAUSED
    record = engine.prepare(flow, topic(), reuse=Reuse.of([paused, old]))
    assert record.resolve("step:make").data == {"text": "new"}  # type: ignore[union-attr]
    # Its text is not the one that the old "read" was made from.
    assert _states(record) == {"make": "reused", "read": "pending"}
    assert _states(engine.prepare(flow, topic(), reuse=Reuse.of([old]))) == {
        "make": "reused",
        "read": "reused",
    }


def _limit() -> str:
    raise RateLimitedError("Too many requests.", retry_after=30)


def test_a_text_edited_by_hand_is_what_the_next_steps_read() -> None:
    flow, maker, reader = _chain()
    engine, _ = make_engine(maker, reader)
    before = engine.start(flow, topic()).record
    written = before.outputs()["text"]
    edited = written.model_copy(update={"id": "art-edited", "data": {"text": "by hand"}})
    reuse = Reuse.of([before], edits={written.id: edited})
    after = engine.start(flow, topic(), reuse=reuse).record
    assert _states(after) == {"make": "reused", "read": "succeeded"}
    assert reader.calls[-1]["text"].data == {"text": "by hand"}  # type: ignore[attr-defined]
    state = after.steps["make"]
    assert (state.artifact_id, state.generated_id) == ("art-edited", written.id)
    assert state.detail == f"taken over from {before.run_id}, as edited"
    # Nothing changed since, so nothing runs; a newer edit of the same text counts again.
    assert _states(engine.prepare(flow, topic(), reuse=Reuse.of([after], edits=reuse.edits))) == {
        "make": "reused",
        "read": "reused",
    }
    newer = edited.model_copy(update={"id": "art-newer", "data": {"text": "by hand, again"}})
    again = engine.prepare(flow, topic(), reuse=Reuse.of([after], edits={written.id: newer}))
    assert _states(again)["read"] == "pending"


@pytest.mark.parametrize(
    "settings",
    [
        {"model": "another-model"},
        {"temperature": 0.1},
        {"agent_overrides": {"copywriter": AgentRoute(max_tokens=333)}},
        {"agent_overrides": {"critic": AgentRoute(model="another-critic")}},
    ],
)
def test_other_model_settings_do_not_take_over(first: RunRecord, settings: dict[str, Any]) -> None:
    engine, _ = _library_engine(**settings)
    record = engine.prepare(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([first]))
    assert _states(record)["copy"] == "pending"


def _key(**settings: Any) -> str | None:
    """The key of a reviewed core copy at Groq."""
    router = ProviderRouter(isolated_settings(provider="groq", groq_api_key="k" * 24, **settings))
    registry = default_registry()
    write = step("copy", "copywriter", review=ReviewSpec(critic="critic"))
    writer, judge = registry.spec("copywriter"), registry.spec("critic")
    return reuse_key(fingerprint(write, writer, {}, judge), writer, judge, router, {}, None)


def test_the_key_names_the_model_that_really_judges() -> None:
    """The defaults give the critic the model of the writer, and then another one judges."""
    groq = BUILTIN_PROFILES["groq"]
    writer = groq.model_for(ModelClass.STANDARD)
    assert groq.model_for(ModelClass.SMALL) == writer
    other = groq.model_for(ModelClass.STRONG)
    assert _key() == _key(agent_overrides={"critic": AgentRoute(model=other)})
    # Who asks for the writer's own model as the critic gets it: this is another review.
    assert _key() != _key(agent_overrides={"critic": AgentRoute(model=writer)})


def test_the_way_to_enforce_the_form_is_not_in_the_key() -> None:
    assert _key(strict_schema=False) == _key(strict_schema=True)


def test_other_research_tools_do_not_take_over(first: RunRecord) -> None:
    engine, _ = _library_engine()
    offline = WorkflowEngine(engine.registry, engine.router, tools=ToolBox())
    record = offline.prepare(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([first]))
    assert not [s for s, state in _states(record).items() if state == "reused"]


def test_a_resume_keeps_finished_steps_when_the_provider_changed() -> None:
    """After an exhausted quota, the usual way on is another model."""
    flow, maker, reader = _chain()
    broken = FakeProvider(lambda r: _limit() if r.metadata["agent"] == "reader" else "text")
    engine, _ = make_engine(maker, reader, provider=broken)
    paused = engine.start(flow, topic()).record
    other = isolated_settings(provider="fake", model="another-model")
    engine2, fake = make_engine(maker, reader, store=engine.store, settings=other)
    assert engine2.resume(paused.run_id).ok
    assert [r.metadata["agent"] for r in fake.requests] == ["reader"]


def _simulated(record: RunRecord) -> RunRecord:
    """The run as if its configured provider had been down and the demo had answered."""
    changed = record.model_copy(deep=True)
    for key, value in changed.artifacts.items():
        by = value.produced_by.model_copy(update={"fallback_from": "groq"})
        changed.artifacts[key] = value.model_copy(update={"produced_by": by})
    return changed


def _damaged(record: RunRecord) -> RunRecord:
    """The run as if the contracts of the deliverables had changed since."""
    changed = record.model_copy(deep=True)
    for key, value in changed.artifacts.items():
        changed.artifacts[key] = value.model_copy(update={"data": {"nothing": "useful"}})
    return changed


@pytest.mark.parametrize("spoil", [_simulated, _damaged])
def test_results_that_must_not_be_used_again(first: RunRecord, spoil: Any) -> None:
    engine, _ = _library_engine()
    record = engine.prepare(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([spoil(first)]))
    assert not [s for s, state in _states(record).items() if state == "reused"]


def test_a_simulated_run_is_not_the_start_of_a_real_one(first: RunRecord) -> None:
    settings = isolated_settings(provider="groq", api_key="gsk_test_key_0123456789")
    engine = WorkflowEngine(
        default_registry(), ProviderRouter(settings), tools=ToolBox([OfflineSearch()])
    )
    record = engine.prepare(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([first]))
    assert not [s for s, state in _states(record).items() if state == "reused"]


def test_a_result_with_parts_left_out_is_made_again_unless_a_person_finished_it() -> None:
    class Half(make_agent("maker", inputs=(InputSpec(name="topic", kind=INPUT_KIND),))):  # type: ignore[misc]
        def run(self, inputs: Mapping[str, Artifact], ctx: Any) -> AgentOutput:
            output: AgentOutput = super().run(inputs, ctx)
            return output.model_copy(update={"complete": False})

    flow, _, reader = _chain()
    engine, _ = make_engine(Half, reader)
    before = engine.start(flow, topic()).record
    assert before.steps["make"].incomplete and before.steps["make"].status is StepStatus.SUCCEEDED
    record = engine.prepare(flow, topic(), reuse=Reuse.of([before]))
    assert _states(record) == {"make": "pending", "read": "pending"}
    written = before.outputs()["text"]
    edits = {written.id: written.model_copy(update={"id": "art-edited", "data": {"text": "whole"}})}
    record = engine.prepare(flow, topic(), reuse=Reuse.of([before], edits=edits))
    assert _states(record)["make"] == "reused"


# --------------------------------------------------------------------------- #
# One step only
# --------------------------------------------------------------------------- #
def test_one_step_runs_again_and_nothing_after_it(first: RunRecord) -> None:
    engine, fake = _library_engine()
    reuse = Reuse.of([first], only="email")
    record = engine.start(FULL, {"brief": CAMPAIGN}, reuse=reuse).record
    assert record.status is RunStatus.COMPLETED
    assert _ran(record) == {"email"} and fake.call_count == 1
    assert _states(record)["report"] == SkipReason.NOT_REQUESTED.value
    # The next complete run finds everything else in this record, and makes the report new.
    following = engine.prepare(FULL, {"brief": CAMPAIGN}, reuse=Reuse.of([record]))
    assert {s for s, state in _states(following).items() if state == "pending"} == {"report"}


def test_one_step_brings_the_steps_it_needs(first: RunRecord) -> None:
    brief = CAMPAIGN.model_copy(update={"tone": "calm"})
    engine, _ = _library_engine()
    record = engine.start(FULL, {"brief": brief}, reuse=Reuse.of([first], only="email")).record
    assert record.status is RunStatus.COMPLETED
    assert _ran(record) == {"copy", "email"}
    left = {s for s, state in _states(record).items() if state == "not_requested"}
    assert left == {"ads", "social", "visuals", "brand_check", "report"}
    # Without an earlier run the same request makes the chain up to the text.
    alone = _library_engine()[0].start(FULL, {"brief": brief}, reuse=Reuse(only="email")).record
    assert _ran(alone) == {"audience", "market", "positioning", "copy", "email"}
