"""The next run of a campaign: what its plan promises, takes over, brings back and refuses."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import AgentRoute, Settings
from campaign_forge.domain.brand import BrandProfile, Disclaimer
from campaign_forge.domain.brief import Budget, Objective
from campaign_forge.domain.campaign import BriefDraft, Setting, VersionOrigin
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    ConfigurationError,
    ConflictError,
    NotFoundError,
    RateLimitedError,
)
from campaign_forge.orchestration import RunRecord
from campaign_forge.orchestration.templates import get_template
from campaign_forge.providers import FakeProvider
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import CampaignPlan, CampaignView, Content
from campaign_forge.services.reuse import EARLIER_RUNS

from .test_campaigns import BRIEF, ME, OTHER, _fail, _generate, _new, _platform, _versions
from .test_reuse import AFTER_CHANNELS, OLD_RUN

CALM = BRIEF.model_copy(update={"tone": "calm"})
OTHER_CHANNELS = BRIEF.model_copy(update={"channels": ["linkedin", "email"]})
BRAND = BrandProfile(name="EcoSip", voice="Plain, warm and practical.", guidelines=["Be brief"])
LOUD = BRAND.model_copy(update={"voice": "Loud."})


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(tmp_path)
    yield built
    built.close()


@pytest.fixture
def full(platform: Platform) -> str:
    """A campaign with every text of a full campaign: 14 model calls."""
    campaign_id = _new(platform, workflow="full-campaign")
    assert _calls(_generate(platform, campaign_id)) == 14
    return campaign_id


def _change(platform: Platform, campaign_id: str, brief: BriefDraft) -> None:
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.update(ME, campaign_id, revision=revision, brief=brief)


def _record(view: CampaignView) -> RunRecord:
    assert view.run is not None and view.run.record is not None
    return view.run.record


def _calls(view: CampaignView) -> int:
    record = _record(view)
    assert record.status.value == "completed", record.status_reason
    return record.llm_calls


def _steps(plan: CampaignPlan, status: str = "runs") -> set[str]:
    return {step.id for step in plan.steps if step.status == status}


def _texts(plan: CampaignPlan) -> dict[str, str]:
    return {text.name: text.change for text in plan.deliverables}


def _edit_copy(platform: Platform, campaign_id: str, words: str) -> None:
    view = platform.campaigns.view(ME, campaign_id)
    (copy,) = (c for c in view.content if c.item.name == "copy")
    data = {**copy.version.artifact.data, "tagline": words}
    platform.campaigns.edit(ME, campaign_id, copy.item.id, base=copy.version.number, data=data)


def _answer(platform: Platform, agent: str, **fields: Callable[[str], str]) -> None:
    """The demo always writes the same. Here one agent's text depends on the tone."""

    def respond(request: Any) -> str:
        text = offline_responder(request)
        if request.metadata["agent"] != agent:
            return text
        tone = request.messages[-1].content.split("- Tone: ")[1].split("\n")[0]
        return json.dumps({**json.loads(text), **{n: f(tone) for n, f in fields.items()}})

    platform.engine.router.add_provider("fake", FakeProvider(respond))


# --------------------------------------------------------------------------- #
# The plan and the run say the same
# --------------------------------------------------------------------------- #
CHANGES: dict[str, Any] = {
    "product_name": "EcoSip Cup",
    "product_description": "A steel cup.",
    "target_audience": "students",
    "goal": "get newsletter sign-ups",
    "tone": "calm",
    "channels": ["linkedin", "email"],
    "objective": Objective.LEADS,
    "budget": Budget(amount=5000, currency="EUR"),
    "duration_weeks": 3,
    "key_messages": ["Made in Turin"],
    "exclusions": ["cheap"],
    "language": "it",
}


def test_every_field_of_the_brief_is_tried() -> None:
    assert set(CHANGES) == set(BriefDraft.model_fields), "give the new field a value in CHANGES"


def test_the_plan_is_what_the_run_uses_for_every_type_and_every_change(platform: Platform) -> None:
    for kind in platform.campaigns.types():
        campaign_id = _new(platform, workflow=kind.id)
        assert _calls(_generate(platform, campaign_id)) > 0
        brief = BRIEF
        for name, value in CHANGES.items():
            brief = brief.model_copy(update={name: value})
            _change(platform, campaign_id, brief)
            plan = platform.campaigns.plan(ME, campaign_id)
            where = f"{kind.id}, {name}"
            if plan.up_to_date:
                # No text of this type depends on the field, and none is marked as behind.
                assert plan.expected_calls == 0 and not _steps(plan), where
                view = platform.campaigns.view(ME, campaign_id)
            else:
                view = _generate(platform, campaign_id, expected_calls=plan.expected_calls)
                assert _calls(view) == plan.expected_calls <= plan.all_calls, where
                record = _record(view)
                assert {s.step_id for s in record.steps.values() if s.attempts} == _steps(plan)
                reused = {s.step_id for s in record.steps.values() if s.reused_from}
                assert reused == _steps(plan, "taken_over"), where
            assert not any(c.outdated for c in view.content if c.item.name in _texts(plan)), where


def test_a_plan_names_what_is_taken_over_and_from_which_run(platform: Platform, full: str) -> None:
    first = _record(platform.campaigns.view(ME, full)).run_id
    assert platform.campaigns.plan(ME, full).up_to_date
    _change(platform, full, OTHER_CHANNELS)
    plan = platform.campaigns.plan(ME, full)
    assert (plan.expected_calls, plan.all_calls, plan.up_to_date) == (6, 14, False)
    assert _steps(plan) == AFTER_CHANNELS
    assert _steps(plan, "taken_over") == {"audience", "market", "positioning", "copy", "email"}
    for step in plan.steps:
        assert (step.taken_from.id if step.taken_from else None) == (
            first if step.status == "taken_over" else None
        )
    assert _texts(plan) == {
        "plan": "written",
        "copy": "kept",
        "ads": "written",
        "social": "written",
        "email": "kept",
        "visuals": "written",
    }
    view = _generate(platform, full)
    assert view.run is not None
    assert set(view.run.earlier) == {first, view.run.run.run_id}
    assert view.run.earlier[first].started_at < view.run.run.started_at


def test_only_the_texts_that_were_written_get_a_version(platform: Platform, full: str) -> None:
    _change(platform, full, OTHER_CHANNELS)
    behind = {c.item.name for c in platform.campaigns.view(ME, full).content if c.outdated}
    assert behind == {"plan", "ads", "social", "visuals"}  # as the plan says
    ((line,), _) = platform.campaigns.page(ME, limit=5)
    assert (line.items, line.outdated) == (6, 4)
    view = _generate(platform, full)
    assert _versions(view) == {
        "plan": 2,
        "copy": 1,
        "ads": 2,
        "social": 2,
        "email": 1,
        "visuals": 2,
    }
    assert not any(c.outdated for c in view.content)
    assert platform.campaigns.view(ME, full) == view  # and reading it again adds none


def test_a_plan_that_changed_since_is_not_started(platform: Platform, full: str) -> None:
    _change(platform, full, OTHER_CHANNELS)
    plan = platform.campaigns.plan(ME, full)
    _edit_copy(platform, full, "Mine")  # an edit does not change the campaign's revision
    with pytest.raises(ConflictError, match=r"calls now: 7, before: 6"):
        _generate(platform, full, expected_calls=plan.expected_calls)
    assert _calls(_generate(platform, full, expected_calls=7)) == 7


# --------------------------------------------------------------------------- #
# Nothing to do, everything again, one text again
# --------------------------------------------------------------------------- #
def test_nothing_runs_when_nothing_changed(platform: Platform, full: str) -> None:
    before = platform.campaigns.view(ME, full)
    with pytest.raises(ConflictError, match="nothing to write"):
        _generate(platform, full)
    assert platform.campaigns.view(ME, full) == before


def test_the_order_of_the_channels_is_not_a_change(platform: Platform, full: str) -> None:
    turned = BRIEF.model_copy(update={"channels": [c.upper() for c in reversed(BRIEF.channels)]})
    assert turned.channels != BRIEF.channels
    _change(platform, full, turned)
    assert platform.campaigns.plan(ME, full).up_to_date
    assert not any(c.outdated for c in platform.campaigns.view(ME, full).content)


def test_everything_again_takes_nothing_over(platform: Platform, full: str) -> None:
    plan = platform.campaigns.plan(ME, full, fresh=True)
    assert (plan.expected_calls, plan.all_calls) == (14, 14)
    assert not _steps(plan, "taken_over") and set(_texts(plan).values()) == {"written"}
    view = _generate(platform, full, fresh=True)
    assert _calls(view) == 14 and set(_versions(view).values()) == {2}


def test_one_text_again_costs_one_call(platform: Platform, full: str) -> None:
    plan = platform.campaigns.plan(ME, full, only="email")
    assert (plan.expected_calls, plan.all_calls) == (1, 14)
    assert (_steps(plan), _steps(plan, "left_out")) == ({"email"}, {"brand_check", "report"})
    _answer(platform, "email_marketing", name=lambda tone: f"Another {tone} sequence")
    view = _generate(platform, full, only="email", expected_calls=1)
    assert _calls(view) == 1
    assert _versions(view)["email"] == 2 and _versions(view)["copy"] == 1
    # Honest afterwards: the report still describes the old email.
    plan = platform.campaigns.plan(ME, full)
    assert (_steps(plan), plan.expected_calls) == ({"report"}, 1)


def test_one_text_again_leaves_out_what_is_behind(platform: Platform, full: str) -> None:
    _change(platform, full, CALM)
    view = _generate(platform, full, only="email")
    assert _calls(view) == 3  # the copy with its review, then the email
    behind = {c.item.name for c in view.content if c.outdated}
    assert behind == {"ads", "social", "visuals"}


def test_one_text_again_that_cannot_be_asked_for(platform: Platform, full: str) -> None:
    campaigns = platform.campaigns
    with pytest.raises(NotFoundError, match="no text 'poem'"):
        campaigns.plan(ME, full, only="poem")
    with pytest.raises(ConfigurationError, match="not both"):
        campaigns.plan(ME, full, only="email", fresh=True)
    _change(platform, full, BRIEF.model_copy(update={"channels": ["instagram"]}))
    with pytest.raises(ConflictError, match="does not write this text now"):
        campaigns.plan(ME, full, only="email")
    with pytest.raises(NotFoundError):
        campaigns.plan(OTHER, full)


# --------------------------------------------------------------------------- #
# What people did in between
# --------------------------------------------------------------------------- #
def test_later_steps_read_the_text_as_it_was_edited(platform: Platform, full: str) -> None:
    _edit_copy(platform, full, "Cold for 12 hours")
    plan = platform.campaigns.plan(ME, full)
    # Every text that was made from the copy is written again, and the plan says so.
    assert _steps(plan) == {"ads", "social", "email", "visuals", "report"}
    assert [step.id for step in plan.steps if step.edited] == ["copy"]
    assert _texts(plan)["copy"] == "kept"
    assert [text.name for text in plan.deliverables if text.edited] == ["copy"]
    asked = _watch(platform)
    view = _generate(platform, full)
    assert _versions(view)["copy"] == 2  # the edit stays the newest version
    assert "Cold for 12 hours" in "\n".join(asked)
    assert platform.campaigns.plan(ME, full).up_to_date


def _watch(platform: Platform) -> list[str]:
    """The prompts of the model calls from now on."""
    prompts: list[str] = []

    def respond(request: Any) -> str:
        prompts.append(request.messages[-1].content)
        return offline_responder(request)

    platform.engine.router.add_provider("fake", FakeProvider(respond))
    return prompts


def _copy(view: CampaignView) -> Content:
    (copy,) = (c for c in view.content if c.item.name == "copy")
    return copy


@pytest.mark.parametrize("way", ["a change", "an option"])
def test_later_steps_read_what_a_person_asked_for(platform: Platform, full: str, way: str) -> None:
    """A model wrote these words, but a person wanted them, as with an edit (ADR-061)."""
    words = "Cold until the last lesson"
    answer = {"item": words, "options": [words]}
    platform.engine.router.add_provider("fake", FakeProvider(lambda _: json.dumps(answer)))
    copy = _copy(platform.campaigns.view(ME, full))
    if way == "a change":
        platform.refine.refine(
            ME, full, copy.item.id, base=1, part="tagline", instruction="Say how long"
        )
    else:
        platform.refine.offer(ME, full, copy.item.id, base=1, part="tagline")
        (offer,) = platform.refine.about(ME, full, copy.item.id).offers
        platform.refine.pick(ME, full, copy.item.id, offer.options.id, option=0, base=1)
    copy = _copy(platform.campaigns.view(ME, full))
    assert copy.version.number == 2 and copy.version.artifact.data["tagline"] == words

    plan = platform.campaigns.plan(ME, full)
    # As after an edit: the copy stays, and what was made from it is written again.
    assert _steps(plan) == {"ads", "social", "email", "visuals", "report"}
    assert [step.id for step in plan.steps if step.edited] == ["copy"]
    asked = _watch(platform)
    view = _generate(platform, full, expected_calls=plan.expected_calls)
    assert _calls(view) == plan.expected_calls
    assert _versions(view)["copy"] == 2
    assert words in "\n".join(asked)
    assert platform.campaigns.plan(ME, full).up_to_date


def test_a_change_of_a_text_is_never_taken_for_a_generation(platform: Platform, full: str) -> None:
    """However many there are: the last generation is still what the next one builds on."""
    generation = _record(platform.campaigns.view(ME, full)).run_id
    for number in range(EARLIER_RUNS + 1):
        email = next(c for c in platform.campaigns.view(ME, full).content if c.item.name == "email")
        words = json.dumps({"item": f"Subject {number}"})
        platform.engine.router.add_provider("fake", FakeProvider(lambda _, words=words: words))
        platform.refine.refine(
            ME,
            full,
            email.item.id,
            base=email.version.number,
            part="emails.0.subject",
            instruction="Another subject",
        )
    platform.engine.router.add_provider("fake", FakeProvider(offline_responder))
    view = platform.campaigns.view(ME, full)
    assert _versions(view)["email"] == EARLIER_RUNS + 2
    assert _record(view).run_id != generation
    plan = platform.campaigns.plan(ME, full)
    # Only the report reads the emails, and it is no text of the campaign.
    assert _steps(plan) == {"report"}
    assert {s.taken_from.id for s in plan.steps if s.taken_from} == {generation}
    # One of these emails again: the emails of a generation, not the changed subject.
    asked = _watch(platform)
    view = _generate(platform, full, only="email")
    assert _calls(view) == 1 and "Subject 10" not in "\n".join(asked)
    assert _versions(view)["email"] == EARLIER_RUNS + 3


def test_an_edit_that_is_taken_back_changes_nothing(platform: Platform, full: str) -> None:
    _edit_copy(platform, full, "Mine")
    assert not platform.campaigns.plan(ME, full).up_to_date
    view = platform.campaigns.view(ME, full)
    (copy,) = (c for c in view.content if c.item.name == "copy")
    platform.campaigns.restore(ME, full, copy.item.id, number=1, base=2)
    plan = platform.campaigns.plan(ME, full)
    assert plan.up_to_date and not any(text.edited for text in plan.deliverables)


def test_going_back_to_an_earlier_brief_brings_its_texts_back(
    platform: Platform, full: str
) -> None:
    _answer(platform, "copywriter", tagline=lambda tone: f"In a {tone} tone")
    _edit_copy(platform, full, "Mine")
    _generate(platform, full)  # copy 2 is the edit; ads, social, email, visuals are at 2
    _change(platform, full, CALM)
    assert _calls(_generate(platform, full)) == 8
    _change(platform, full, BRIEF)
    plan = platform.campaigns.plan(ME, full)
    assert (plan.expected_calls, plan.up_to_date, _steps(plan)) == (0, False, set())
    assert set(_texts(plan).items()) >= {("copy", "returns"), ("email", "returns")}
    assert _texts(plan)["plan"] == "kept"  # the marketing plan does not depend on the tone
    view = _generate(platform, full)
    (copy,) = (c for c in view.content if c.item.name == "copy")
    assert copy.version.artifact.data["tagline"] == "Mine"
    assert (copy.version.origin, copy.version.restored_from) == (VersionOrigin.RESTORED, 2)
    assert not any(c.outdated for c in view.content)
    assert platform.campaigns.plan(ME, full).up_to_date
    # The calm texts were not replaced by this: they come back in the same way.
    _change(platform, full, CALM)
    view = _generate(platform, full)
    (copy,) = (c for c in view.content if c.item.name == "copy")
    assert copy.version.artifact.data["tagline"] == "In a calm tone"
    assert _calls(view) == 0


def test_a_simulated_record_without_calls_is_still_simulated(platform: Platform, full: str) -> None:
    from campaign_forge.exports import is_simulated

    _change(platform, full, CALM)
    _generate(platform, full)
    _change(platform, full, BRIEF)
    record = _record(_generate(platform, full))
    assert record.llm_calls == 0 and is_simulated(record)


# --------------------------------------------------------------------------- #
# The brand
# --------------------------------------------------------------------------- #
def _follow(platform: Platform, campaign_id: str, brand: BrandProfile | None) -> None:
    """Give the campaign this brand: the one it has gets the new content."""
    campaigns, brands = platform.campaigns, platform.brands
    now = campaigns.view(ME, campaign_id)
    if brand is None or now.brand is None:
        brand_id = None if brand is None else brands.create(ME, brand).brand.id
        revision = now.campaign.revision
        campaigns.update(ME, campaign_id, revision=revision, brand_id=brand_id)
    else:
        base = now.brand.profile.fingerprint()
        brands.change(ME, now.brand.id, brand, base=base)


def _behind(view: CampaignView) -> dict[str, tuple[Setting, ...]]:
    return {c.item.name: c.outdated_by for c in view.content if c.outdated}


@pytest.mark.parametrize(
    "tone, brand, by",
    [
        (False, False, ()),
        (True, False, ("brief",)),
        (False, True, ("brand",)),
        (True, True, ("brief", "brand")),
    ],
)
def test_a_text_is_behind_when_a_new_run_writes_it_again(
    platform: Platform, tone: bool, brand: bool, by: tuple[Setting, ...]
) -> None:
    campaign_id = _new(platform, workflow="full-campaign")
    _follow(platform, campaign_id, BRAND)
    _generate(platform, campaign_id)
    if tone:
        _change(platform, campaign_id, CALM)
    if brand:
        _follow(platform, campaign_id, LOUD)
    # The marketing plan reads neither of the two.
    written = {"copy", "ads", "social", "email", "visuals"} if by else set()
    plan = platform.campaigns.plan(ME, campaign_id)
    view = platform.campaigns.view(ME, campaign_id)
    assert {n for n, change in _texts(plan).items() if change == "written"} == written
    assert _behind(view) == dict.fromkeys(written, by)
    ((line,), _) = platform.campaigns.page(ME, limit=5)
    assert line.outdated == len(written)
    waiting = [(entry.reason, entry.outdated) for entry in platform.manager.attention(ME)]
    assert waiting == ([("outdated", 5)] if by else [])
    assert plan.up_to_date is not bool(by)
    if by:
        view = _generate(platform, campaign_id, expected_calls=plan.expected_calls)
        assert _calls(view) == plan.expected_calls
        assert _behind(view) == {} and platform.campaigns.plan(ME, campaign_id).up_to_date


def test_a_changed_brand_repeats_the_steps_that_read_it_and_what_follows(
    platform: Platform,
) -> None:
    for kind in platform.campaigns.types():
        if not kind.takes_brand:
            continue
        definition = get_template(kind.id)
        readers = {s.id for s in definition.steps if "input:brand" in s.inputs.values()}
        campaign_id = _new(platform, workflow=kind.id)
        _follow(platform, campaign_id, BRAND.model_copy(update={"name": kind.name}))
        _generate(platform, campaign_id)
        for brand in (LOUD.model_copy(update={"name": kind.name}), None):
            _follow(platform, campaign_id, brand)
            plan = platform.campaigns.plan(ME, campaign_id)
            again = readers | definition.descendants(readers)
            if brand is None:
                again -= {"brand_check"}  # it is there for a brand only
            assert _steps(plan) == again, (kind.id, brand)
            changed = {n for n, change in _texts(plan).items() if change == "written"}
            assert _behind(platform.campaigns.view(ME, campaign_id)).keys() == changed
            _generate(platform, campaign_id, expected_calls=plan.expected_calls)


def test_going_back_to_an_earlier_brand_brings_its_texts_back(platform: Platform) -> None:
    campaign_id = _new(platform, workflow="full-campaign")
    _follow(platform, campaign_id, BRAND)
    first = _versions(_generate(platform, campaign_id))
    _follow(platform, campaign_id, LOUD)
    _generate(platform, campaign_id)
    _follow(platform, campaign_id, BRAND)
    plan = platform.campaigns.plan(ME, campaign_id)
    assert (plan.expected_calls, plan.up_to_date) == (0, False)
    assert {n for n, change in _texts(plan).items() if change == "returns"} == set(first) - {"plan"}
    view = _generate(platform, campaign_id)
    assert _calls(view) == 0 and _behind(view) == {}


def test_the_plan_counts_without_the_words_of_the_brand_but_the_run_has_them(
    platform: Platform,
) -> None:
    """The demo does not know the words. A repair of its text would be counted in the plan."""
    campaign_id = _new(platform)
    _follow(platform, campaign_id, BRAND)
    before = platform.campaigns.plan(ME, campaign_id)
    strict = BRAND.model_copy(
        update={
            "banned_terms": ["EcoSip"],
            "disclaimers": [Disclaimer(text="Keep it out of the dishwasher.")],
        }
    )
    _follow(platform, campaign_id, strict)
    plan = platform.campaigns.plan(ME, campaign_id)
    assert (plan.expected_calls, plan.all_calls) == (before.expected_calls, before.all_calls)
    assert all(step.status == "runs" for step in plan.steps)
    view = _generate(platform, campaign_id, expected_calls=plan.expected_calls)
    record = view.run.record if view.run else None
    assert record is not None and record.inputs["brand"].as_model(BrandProfile) == strict


# --------------------------------------------------------------------------- #
# Runs that stopped, old records, other settings
# --------------------------------------------------------------------------- #
def test_a_cancelled_run_is_continued_by_the_next_one(platform: Platform) -> None:
    campaign_id = _new(platform, workflow="full-campaign")
    provider = FakeProvider(_until_the_copy)
    platform.engine.router.add_provider("fake", provider)
    paused = _generate(platform, campaign_id)
    assert paused.run is not None and paused.run.status == "paused"
    platform.campaigns.cancel(ME, campaign_id)
    platform.engine.router.add_provider("fake", FakeProvider(offline_responder))
    plan = platform.campaigns.plan(ME, campaign_id)
    assert _steps(plan, "taken_over") == {"audience", "market", "positioning", "strategy"}
    assert _calls(_generate(platform, campaign_id)) == plan.expected_calls == 8


def _until_the_copy(request: Any) -> str:
    if request.metadata["agent"] == "copywriter":
        raise RateLimitedError("Too many requests.", retry_after=30)
    return offline_responder(request)


def test_a_campaign_run_from_before_this_change_resumes(platform: Platform) -> None:
    """Its record has the old fingerprints; nothing that was finished is asked for again."""
    campaign_id = _new(platform, workflow="full-campaign")
    old = RunRecord.model_validate(json.loads(OLD_RUN.read_text(encoding="utf-8")))
    platform.engine.store.save(old)
    platform.campaigns._store.link_run(ME, campaign_id, old.run_id, revision=1, status="starting")
    provider = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", provider)
    before = platform.campaigns.view(ME, campaign_id)
    assert before.run is not None and before.run.status == "paused"
    assert _versions(before) == {"plan": 1, "copy": 1}
    platform.campaigns.resume(ME, campaign_id)
    view = platform.campaigns.view(ME, campaign_id)
    assert set(_versions(view)) == {"plan", "copy", "ads", "social", "email", "visuals"}
    assert set(_versions(view).values()) == {1}
    asked = {r.metadata["agent"] for r in provider.requests}
    assert not asked & {"audience_research", "market_research", "positioning", "copywriter"}
    # Nothing says with which model it was made, so a new run starts from nothing.
    assert platform.campaigns.plan(ME, campaign_id).expected_calls == 14


def test_a_damaged_record_is_left_out_of_the_plan(platform: Platform, tmp_path: Path) -> None:
    campaign_id = _new(platform)
    _generate(platform, campaign_id)
    (path,) = (p for p in (tmp_path / "runs").rglob("run-*.json") if "summary" not in p.name)
    path.write_text("{", encoding="utf-8")
    plan = platform.campaigns.plan(ME, campaign_id)
    assert not plan.up_to_date and not _steps(plan, "taken_over")


def test_another_model_writes_everything_again(tmp_path: Path) -> None:
    first = _platform(tmp_path)
    campaign_id = _new(first)
    _generate(first, campaign_id)
    first.close()
    second = _platform(tmp_path, model="another-model")
    try:
        plan = second.campaigns.plan(ME, campaign_id)
        assert plan.expected_calls == plan.all_calls > 0
    finally:
        second.close()


@pytest.mark.parametrize(
    "settings, again",
    [
        # Another critic can send back a text that the old one let pass.
        (
            {"agent_overrides": {"critic": AgentRoute(model="another-critic")}},
            {"copy", "ads", "social", "email", "visuals", "report"},
        ),
        # How the provider is held to the form of an answer says nothing about the text.
        ({"strict_schema": False}, set()),
    ],
)
def test_what_a_new_setting_makes_a_campaign_write_again(
    tmp_path: Path, settings: dict[str, Any], again: set[str]
) -> None:
    first = _platform(tmp_path)
    campaign_id = _new(first, workflow="full-campaign")
    _generate(first, campaign_id)
    first.close()
    second = _platform(tmp_path, **settings)
    try:
        plan = second.campaigns.plan(ME, campaign_id)
        assert _steps(plan) == again and plan.up_to_date is not bool(again)
        if again:
            assert _calls(_generate(second, campaign_id)) == plan.expected_calls
    finally:
        second.close()


def test_a_text_is_as_far_behind_after_an_edit_as_before(platform: Platform, full: str) -> None:
    def behind(name: str) -> tuple[bool, bool, int]:
        """In the list, on its page, and in the campaign table."""
        campaigns = platform.campaigns
        (content,) = (c for c in campaigns.view(ME, full).content if c.item.name == name)
        page = campaigns.content(ME, full, content.item.id)
        campaigns.check(ME, full, content.item.id, page.version.artifact.data)
        ((line,), _) = campaigns.page(ME, limit=1)
        return content.outdated, page.outdated, line.outdated

    _change(platform, full, OTHER_CHANNELS)  # the plan depends on it, the copy does not
    before = behind("copy"), behind("plan")
    assert before == ((False, False, 4), (True, True, 4))
    _edit_copy(platform, full, "Mine")
    assert (behind("copy"), behind("plan")) == before
    _change(platform, full, CALM)
    assert behind("copy")[:2] == (True, True)
    _edit_copy(platform, full, "Mine, again")  # an edit does not make it answer the new brief
    assert behind("copy")[:2] == (True, True)
    _change(platform, full, BRIEF)
    assert behind("copy") == (False, False, 0)


def test_the_api_v1_and_the_command_line_start_from_nothing(platform: Platform, full: str) -> None:
    run_id = platform.start_campaign(ME, "full-campaign", {"brief": BRIEF.brief()})
    record = platform.engine.get(run_id, scope=ME)
    assert record.llm_calls == 14 and not any(s.reused_from for s in record.steps.values())


def test_a_failed_step_is_all_that_a_new_run_repeats(platform: Platform) -> None:
    campaign_id = _new(platform)
    _fail(platform, *[RateLimitedError("slow down", retry_after=5.0)])
    assert _record(_generate(platform, campaign_id)).status.value == "paused"
    platform.campaigns.cancel(ME, campaign_id)
    assert isinstance(platform.settings, Settings)
    plan = platform.campaigns.plan(ME, campaign_id)
    assert _calls(_generate(platform, campaign_id)) == plan.expected_calls
