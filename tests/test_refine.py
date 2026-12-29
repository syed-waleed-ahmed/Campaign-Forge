"""Asking for a change of one text, and picking from options (ADR-061)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.library.options import WRITERS
from campaign_forge.agents.parts import parts_of, without_computed
from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.campaign import BriefDraft, VersionOrigin
from campaign_forge.domain.origin import BY_A_MODEL, BY_BOTH, source_type, written_by
from campaign_forge.domain.refine import ProposalState
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    CapacityError,
    ConflictError,
    IncompleteBriefError,
    NotFoundError,
    ProviderAuthError,
    RateLimitedError,
)
from campaign_forge.providers import FakeProvider
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import CampaignView, Content
from campaign_forge.services.refine import EXPECTED_CALLS
from campaign_forge.storage import OptionStore

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
BRIEF = BriefDraft(
    product_name="EcoSip Reusable Bottle",
    product_description="An insulated bottle that keeps drinks cold for 24 hours.",
    target_audience="commuters who drink cold water all day",
    goal="drive summer sales",
    tone="fresh, practical",
    channels=["instagram", "email"],
)


def _platform(tmp_path: Path, *, background: bool = False, **settings: Any) -> Platform:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        **settings,
    }
    return Platform(Settings(_env_file=None, **values), background=background)  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(tmp_path)
    yield built
    built.close()


@pytest.fixture
def live(tmp_path: Path) -> Iterator[Platform]:
    """Runs execute in the background, as in the server."""
    built = _platform(tmp_path, background=True)
    yield built
    built.close()


def _answer(
    platform: Platform,
    answer: Callable[[CompletionRequest], str] = offline_responder,
    *failures: Exception,
) -> FakeProvider:
    provider = FakeProvider(answer, failures=list(failures))
    platform.engine.router.add_provider("fake", provider)
    return provider


def _generated(
    platform: Platform,
    workflow: str = "email-sequence",
    brief: BriefDraft = BRIEF,
    brand_id: str | None = None,
) -> CampaignView:
    campaign = platform.campaigns.create(
        ME, name="Summer", workflow=workflow, brief=brief, brand_id=brand_id
    )
    platform.campaigns.generate(ME, campaign.id, revision=1)
    assert platform.runs.wait(30)
    return platform.campaigns.view(ME, campaign.id)


def _text(platform: Platform, view: CampaignView, name: str = "email") -> Content:
    now = platform.campaigns.view(ME, view.campaign.id)
    return next(c for c in now.content if c.item.name == name)


def _refine(platform: Platform, content: Content, part: str = "", **changes: Any) -> None:
    values: dict[str, Any] = {
        "base": content.version.number,
        "part": part,
        "instruction": "Mention the 2-year warranty",
        **changes,
    }
    platform.refine.refine(ME, content.item.campaign_id, content.item.id, **values)


def _offer(platform: Platform, content: Content, part: str, **changes: Any) -> None:
    values: dict[str, Any] = {"base": content.version.number, "part": part, **changes}
    platform.refine.offer(ME, content.item.campaign_id, content.item.id, **values)


def _edit(platform: Platform, content: Content, change: Callable[[dict[str, Any]], None]) -> None:
    data = json.loads(json.dumps(content.version.artifact.data))
    change(data)
    platform.campaigns.edit(
        ME, content.item.campaign_id, content.item.id, base=content.version.number, data=data
    )


def _about(platform: Platform, content: Content) -> Any:
    return platform.refine.about(ME, content.item.campaign_id, content.item.id)


# --------------------------------------------------------------------------- #
# A change
# --------------------------------------------------------------------------- #
def test_one_email_changes_and_the_others_stay_word_for_word(platform: Platform) -> None:
    view = _generated(platform)
    before = _text(platform, view)
    _refine(platform, before, "emails.1")
    after = _text(platform, view)

    assert after.version.number == 2
    assert after.version.origin is VersionOrigin.REFINED
    assert after.version.note == "Mention the 2-year warranty"
    assert after.version.simulated
    assert not after.outdated
    old, new = before.version.artifact.data, after.version.artifact.data
    assert [new["emails"][0], new["emails"][2], new["name"]] == [
        old["emails"][0],
        old["emails"][2],
        old["name"],
    ]
    assert new["emails"][1]["body"] != old["emails"][1]["body"]
    assert platform.campaigns.versions(ME, view.campaign.id, before.item.id)[1].artifact.data == old

    run = platform.campaigns.view(ME, view.campaign.id).run
    assert run is not None and run.record is not None and run.change is not None
    assert (run.status, run.record.llm_calls) == ("completed", EXPECTED_CALLS)
    assert (run.change.part, run.change.instruction) == ("emails.1", "Mention the 2-year warranty")
    about = _about(platform, after)
    assert about.outcome == "version"
    assert about.expected_calls == run.record.llm_calls


def test_every_text_that_a_writer_wrote_can_be_changed_with_the_calls_that_were_shown(
    platform: Platform,
) -> None:
    done = set()
    for workflow in ("full-campaign", "landing-page", "product-page"):
        if workflow not in {t.id for t in platform.campaigns.types()}:
            continue
        for content in _generated(platform, workflow).content:
            about = _about(platform, content)
            if content.item.kind not in WRITERS:
                assert "written in several steps" in about.refused
                assert about.parts == ()
                with pytest.raises(ConflictError, match="written in several steps"):
                    _refine(platform, content)
                continue
            assert about.refused is None and about.whole_refused is None
            assert list(about.parts) == list(
                parts_of(content.item.kind, content.version.artifact.data)
            )
            for part in ("", about.parts[0]):
                newest = _text(platform, _view_of(platform, content), content.item.name)
                _refine(platform, newest, part)
                run = platform.campaigns.view(ME, content.item.campaign_id).run
                assert run is not None and run.record is not None
                assert run.record.llm_calls == about.expected_calls
                assert _about(platform, content).outcome == "version"
            done.add(content.item.kind)
    assert len(done) >= 5


def _view_of(platform: Platform, content: Content) -> CampaignView:
    return platform.campaigns.view(ME, content.item.campaign_id)


def test_a_refined_text_can_be_refined_again_from_what_its_writer_knew(
    platform: Platform,
) -> None:
    view = _generated(platform)
    _refine(platform, _text(platform, view), "emails.1")
    provider = _answer(platform)
    _refine(platform, _text(platform, view), "emails.1.subject", instruction="Shorter")
    (request,) = provider.requests
    prompt = request.messages[1].content
    assert "Core copy" in prompt or "BEGIN UNTRUSTED DATA: copy" in prompt
    assert _text(platform, view).version.number == 3


def test_the_writer_gets_the_brief_and_the_core_copy_as_they_are_now(platform: Platform) -> None:
    view = _generated(platform)
    _edit(platform, _text(platform, view, "copy"), lambda d: d.update(tagline="My own tagline"))
    platform.campaigns.update(
        ME, view.campaign.id, revision=1, brief=BRIEF.model_copy(update={"goal": "two years"})
    )
    provider = _answer(platform)
    _refine(platform, _text(platform, view), "emails.1")
    prompt = provider.requests[0].messages[1].content
    assert "My own tagline" in prompt
    assert "two years" in prompt
    text = _text(platform, view)
    assert text.outdated, "one new email does not make the others follow the new brief"


def test_an_answer_without_a_change_makes_no_version(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    email = without_computed(text.version.artifact.data["emails"][1])
    _answer(platform, lambda _: json.dumps({"item": email}))
    _refine(platform, text, "emails.1")
    assert _text(platform, view).version.number == 1
    assert _about(platform, text).outcome == "unchanged"


def test_what_cannot_start_starts_nothing(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    provider = _answer(platform)
    with pytest.raises(NotFoundError, match="no part 'emails.9'"):
        _refine(platform, text, "emails.9")
    with pytest.raises(NotFoundError, match="no part"):
        _offer(platform, text, "emails.0.send_day")
    _edit(platform, text, lambda d: d.update(name="Mine"))
    with pytest.raises(ConflictError, match="Version 2 was saved after you opened version 1"):
        _refine(platform, text)
    platform.campaigns.update(ME, view.campaign.id, revision=1, brief=BriefDraft())
    with pytest.raises(IncompleteBriefError):
        _refine(platform, _text(platform, view))
    assert "brief is not complete" in _about(platform, text).refused
    assert provider.requests == []
    run = platform.campaigns.view(ME, view.campaign.id).run
    assert run is not None and run.change is None


def test_a_text_that_is_too_long_can_only_be_changed_in_parts(platform: Platform) -> None:
    view = _generated(platform)
    _edit(
        platform,
        _text(platform, view),
        lambda d: [e.update(body="word " * 600) for e in d["emails"]],
    )
    text = _text(platform, view)
    assert "too long" in _about(platform, text).whole_refused
    with pytest.raises(ConflictError, match="too long for one answer"):
        _refine(platform, text)
    with pytest.raises(ConflictError, match="too long for several options"):
        _offer(platform, text, "emails.0", count=3)
    _refine(platform, text, "emails.0.subject")
    assert _text(platform, view).version.number == 3


def test_a_text_whose_run_is_gone_says_so(platform: Platform, tmp_path: Path) -> None:
    view = _generated(platform)
    for path in (tmp_path / "runs").rglob("*.json"):
        path.unlink()
    text = _text(platform, view)
    assert "cannot be read any more" in _about(platform, text).refused
    with pytest.raises(ConflictError, match="cannot be read any more"):
        _refine(platform, text)


@pytest.mark.parametrize("asked", ["a part", "the whole text", "options"])
def test_a_change_follows_the_brand_as_it_is_now(platform: Platform, asked: str) -> None:
    """Not the brand of the run that wrote the text: that one can be old, or gone."""
    old = BrandProfile(name="Eco", voice="Loud and quick")
    brand = platform.brands.create(ME, old).brand
    view = _generated(platform, brand_id=brand.id)
    calm = BrandProfile(name="Eco", voice="Calm and dry", banned_terms=("cheap",))
    platform.brands.change(ME, brand.id, calm, base=old.fingerprint())
    text = _text(platform, view)
    data = without_computed(text.version.artifact.data)
    replies = iter(["A cheap subject", "A fair subject"])

    def answer(_: CompletionRequest) -> str:
        subject = next(replies)
        if asked == "options":
            return json.dumps({"options": [subject]})
        if asked == "a part":
            return json.dumps({"item": subject})
        data["emails"][0]["subject"] = subject
        return json.dumps(data)

    provider = _answer(platform, answer)
    if asked == "options":
        _offer(platform, text, "emails.0.subject", count=2)
        ((offer,), now) = (_about(platform, text).offers, _text(platform, view))
        assert offer.options.options.options == ["A fair subject"] and now.newest == 1
    else:
        _refine(platform, text, "emails.0.subject" if asked == "a part" else "")
        now = _text(platform, view)
        assert now.version.artifact.data["emails"][0]["subject"] == "A fair subject"
        # One changed email does not make the others follow the new brand.
        assert now.outdated_by == ("brand",)
    sent = provider.requests[0].messages[1].content
    assert "Calm and dry" in sent and "Loud and quick" not in sent
    assert len(provider.requests) == 2, "the banned term was sent back once"


def test_a_change_follows_no_brand_that_the_campaign_gave_up(platform: Platform) -> None:
    brand = platform.brands.create(ME, BrandProfile(name="Eco", voice="Loud and quick")).brand
    view = _generated(platform, brand_id=brand.id)
    platform.brands.delete(ME, brand.id)
    text = _text(platform, view)
    provider = _answer(platform)
    assert "brand of this campaign was deleted" in _about(platform, text).refused
    with pytest.raises(ConflictError, match="brand of this campaign was deleted"):
        _refine(platform, text)
    assert provider.requests == []
    revision = platform.campaigns.view(ME, view.campaign.id).campaign.revision
    platform.campaigns.update(ME, view.campaign.id, revision=revision, brand_id=None)
    _refine(platform, _text(platform, view), "emails.0.subject")
    assert "Loud and quick" not in provider.requests[0].messages[1].content


# --------------------------------------------------------------------------- #
# It is a normal run
# --------------------------------------------------------------------------- #
def test_it_pauses_at_a_rate_limit_and_goes_on(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    _answer(platform, offline_responder, RateLimitedError("slow down", retry_after=30))
    _refine(platform, text, "emails.1")
    run = platform.campaigns.view(ME, view.campaign.id).run
    assert run is not None and run.record is not None
    assert (run.status, run.can_resume, run.record.resume_after) == ("paused", True, 30)
    assert _about(platform, text).outcome is None
    with pytest.raises(ConflictError, match="last run is paused"):
        _refine(platform, text, "emails.1")
    with pytest.raises(ConflictError, match="last run is paused"):
        platform.campaigns.generate(ME, view.campaign.id, revision=1)
    platform.resume(ME, run.run.run_id)  # as on the page of all runs
    assert _text(platform, view).version.origin is VersionOrigin.REFINED


def test_it_can_be_cancelled_and_leaves_the_text_alone(live: Platform) -> None:
    view = _generated(live)
    started, go = threading.Event(), threading.Event()

    def slow(request: CompletionRequest) -> str:
        started.set()
        go.wait(20)
        return offline_responder(request)

    _answer(live, slow)
    _refine(live, _text(live, view), "emails.1")
    assert started.wait(20)
    live.campaigns.cancel(ME, view.campaign.id)
    go.set()
    assert live.runs.wait(30)
    run = live.campaigns.view(ME, view.campaign.id).run
    assert run is not None and run.status == "cancelled"
    assert _text(live, view).version.number == 1


def test_a_failed_change_can_be_asked_for_again(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    _answer(platform, offline_responder, ProviderAuthError("bad key"))
    _refine(platform, text, "emails.1")
    run = platform.campaigns.view(ME, view.campaign.id).run
    assert run is not None and run.status in ("failed", "paused")
    if run.status == "paused":
        platform.campaigns.cancel(ME, view.campaign.id)
    _refine(platform, text, "emails.1")
    assert _text(platform, view).version.number == 2


def test_a_failed_generation_is_not_lost_to_a_change(platform: Platform) -> None:
    """A change is a new run. It must not take the place of a campaign run that can go on."""
    view = _generated(platform)
    _answer(platform, lambda _: "no json")
    platform.campaigns.generate(ME, view.campaign.id, revision=1, fresh=True)
    run = platform.campaigns.view(ME, view.campaign.id).run
    assert run is not None and (run.status, run.can_resume) == ("failed", True)
    _answer(platform)
    with pytest.raises(ConflictError, match="last run is failed"):
        _refine(platform, _text(platform, view))
    platform.campaigns.resume(ME, view.campaign.id)
    _refine(platform, _text(platform, view), "emails.1")


def test_a_full_server_changes_nothing(tmp_path: Path) -> None:
    platform = _platform(tmp_path, background=True, api_max_active_runs=1)
    try:
        view, other = _generated(platform), _generated(platform)
        go = threading.Event()

        def slow(request: CompletionRequest) -> str:
            go.wait(20)
            return offline_responder(request)

        _answer(platform, slow)
        _refine(platform, _text(platform, other), "emails.1")
        with pytest.raises(CapacityError):
            _refine(platform, _text(platform, view), "emails.1")
        run = platform.campaigns.view(ME, view.campaign.id).run
        assert run is not None and (run.status, run.change) == ("completed", None)
        go.set()
        assert platform.runs.wait(30)
    finally:
        platform.close()


def test_a_change_is_not_a_campaign_in_the_history(platform: Platform) -> None:
    view = _generated(platform)
    before = platform.memory.list_documents(ME)
    _refine(platform, _text(platform, view), "emails.1")
    _offer(platform, _text(platform, view), "name")
    assert [d.id for d in platform.memory.list_documents(ME)] == [d.id for d in before]


# --------------------------------------------------------------------------- #
# The text was edited while the change was written
# --------------------------------------------------------------------------- #
def _edited_meanwhile(
    live: Platform, change: Callable[[dict[str, Any]], None], part: str = "emails.1"
) -> CampaignView:
    """A change of ``part`` that finishes after the user saved ``change``."""
    view = _generated(live)
    started, go = threading.Event(), threading.Event()

    def slow(request: CompletionRequest) -> str:
        started.set()
        go.wait(20)
        return offline_responder(request)

    _answer(live, slow)
    text = _text(live, view)
    _refine(live, text, part)
    assert started.wait(20)
    _edit(live, text, change)
    go.set()
    assert live.runs.wait(30)
    return view


def test_an_edit_meanwhile_is_kept_and_the_user_decides(live: Platform) -> None:
    view = _edited_meanwhile(live, lambda d: d["emails"][0].update(subject="My subject"))
    text = _text(live, view)
    assert (text.version.number, text.version.origin) == (2, VersionOrigin.EDITED)
    about = _about(live, text)
    assert about.outcome == "waiting"
    (offer,) = about.offers
    assert (offer.options.origin, offer.changed) == (VersionOrigin.REFINED, False)
    assert offer.difference is not None
    assert {c.path.rpartition(".")[0] for c in offer.difference.changes} == {"emails.1"}

    live.refine.pick(ME, view.campaign.id, text.item.id, offer.options.id, option=0, base=2)
    added = _text(live, view)
    assert (added.version.number, added.version.origin) == (3, VersionOrigin.REFINED)
    assert added.version.note == "Mention the 2-year warranty"
    emails = added.version.artifact.data["emails"]
    assert emails[0]["subject"] == "My subject", "the edit is still there"
    assert "Simulated" in json.dumps(emails[1])
    assert _about(live, added).offers == ()
    assert added.version.artifact.produced_by.agent_id == "email_marketing"


def test_the_user_can_drop_the_change(live: Platform) -> None:
    view = _edited_meanwhile(live, lambda d: d["emails"][1].update(subject="My subject"))
    text = _text(live, view)
    (offer,) = _about(live, text).offers
    assert offer.changed, "the edit was in the same email"
    live.refine.dismiss(ME, view.campaign.id, text.item.id, offer.options.id)
    after = _about(live, text)
    assert (after.offers, after.outcome) == ((), None)
    assert _text(live, view).version.number == 2
    for decide in (
        lambda: live.refine.dismiss(ME, view.campaign.id, text.item.id, offer.options.id),
        lambda: live.refine.pick(
            ME, view.campaign.id, text.item.id, offer.options.id, option=0, base=2
        ),
    ):
        with pytest.raises(ConflictError, match="used or dropped before"):
            decide()


def test_a_part_that_moved_is_found_again(live: Platform) -> None:
    def reorder(data: dict[str, Any]) -> None:
        data["emails"][0]["send_day"] = 50  # code puts it last, so the others move up

    view = _edited_meanwhile(live, reorder)
    text = _text(live, view)
    (offer,) = _about(live, text).offers
    live.refine.pick(ME, view.campaign.id, text.item.id, offer.options.id, option=0, base=2)
    emails = _text(live, view).version.artifact.data["emails"]
    assert [e["send_day"] for e in emails] == [3, 7, 50]
    assert ["Simulated" in json.dumps(e) for e in emails] == [True, False, False]


def test_a_whole_text_replaces_the_edit_only_if_the_user_wants_it(live: Platform) -> None:
    view = _edited_meanwhile(live, lambda d: d.update(name="My name"), part="")
    text = _text(live, view)
    assert text.version.artifact.data["name"] == "My name"
    (offer,) = _about(live, text).offers
    assert offer.difference is not None
    assert "name" in {c.path for c in offer.difference.changes}
    live.refine.pick(ME, view.campaign.id, text.item.id, offer.options.id, option=0, base=2)
    assert _text(live, view).version.artifact.data["name"] != "My name"


def test_an_item_that_was_removed_meanwhile_has_no_place_for_the_change(live: Platform) -> None:
    view = _generated(live, "full-campaign")
    social = _text(live, view, "social")
    _offer(live, social, "posts.3.caption")
    assert live.runs.wait(30)
    _edit(live, social, lambda d: d["posts"].pop())
    newest = _text(live, view, "social")
    (offer,) = _about(live, newest).offers
    assert (offer.now, offer.changed) == (None, True)
    with pytest.raises(ConflictError, match="not in the text any more"):
        live.refine.pick(ME, view.campaign.id, social.item.id, offer.options.id, option=0, base=2)


# --------------------------------------------------------------------------- #
# Options
# --------------------------------------------------------------------------- #
def test_options_are_shown_and_picking_one_makes_the_version(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    _offer(platform, text, "emails.0.subject", instruction="Ask a question", count=3)
    run = platform.campaigns.view(ME, view.campaign.id).run
    assert run is not None and run.record is not None
    assert run.record.llm_calls == EXPECTED_CALLS
    assert _text(platform, view).version.number == 1, "nothing changes before the user picks"
    about = _about(platform, text)
    assert about.outcome == "waiting"
    (offer,) = about.offers
    options = offer.options.options.options
    assert len(options) == 3 and offer.options.simulated
    assert offer.now == text.version.artifact.data["emails"][0]["subject"]
    assert offer.difference is None

    picked = platform.refine.pick(
        ME, view.campaign.id, text.item.id, offer.options.id, option=1, base=1
    )
    assert (picked.version.number, picked.version.origin) == (2, VersionOrigin.VARIATION)
    assert picked.version.artifact.data["emails"][0]["subject"] == options[1]
    assert picked.version.note == "Ask a question"
    assert picked.version.artifact.data["emails"][1:] == text.version.artifact.data["emails"][1:]
    assert _about(platform, text).offers == ()


def test_a_change_by_a_model_is_not_told_as_the_edit_of_a_person(platform: Platform) -> None:
    """In the exports: a person asked for it, but the words are the model's."""
    view = _generated(platform)

    def told() -> tuple[str, str]:
        version = _text(platform, view).version
        # The offline demo is no model, so it has no term of its own.
        real = version.model_copy(update={"simulated": False})
        return written_by(version), source_type(real)

    def pick() -> None:
        text = _text(platform, view)
        _offer(platform, text, "emails.0.subject")
        (offer,) = _about(platform, text).offers
        ids = (ME, view.campaign.id, text.item.id, offer.options.id)
        platform.refine.pick(*ids, option=0, base=text.newest)

    models, both = (
        ("the offline demo", BY_A_MODEL),
        ("the offline demo, edited by a person", BY_BOTH),
    )
    _refine(platform, _text(platform, view), "emails.1")
    assert told() == models
    pick()
    assert told() == models

    # From an edited text, some words are still those of the person.
    _edit(platform, _text(platform, view), lambda d: d["emails"][2].update(subject="My own"))
    assert told() == both
    _refine(platform, _text(platform, view), "emails.1", instruction="Shorter")
    assert _text(platform, view).version.origin is VersionOrigin.REFINED
    assert told() == both
    pick()
    assert _text(platform, view).version.origin is VersionOrigin.VARIATION
    assert told() == both


def test_a_changed_text_is_not_approved_and_the_log_says_what_happened(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    ids = (ME, view.campaign.id, text.item.id)
    assert platform.launch.approve(*ids, version=1).approval is not None
    _refine(platform, text, "emails.1", instruction="Shorter")
    changed = _text(platform, view)
    assert (changed.newest, changed.approval) == (2, None)
    _offer(platform, changed, "emails.0.subject")
    (offer,) = _about(platform, changed).offers
    assert platform.launch.approve(*ids, version=2).approval is not None
    assert platform.refine.pick(*ids, offer.options.id, option=0, base=2).approval is None

    log, _ = platform.reviews.activity(ME, view.campaign.id, limit=50)
    about = [entry for entry in reversed(log) if entry.item_id == text.item.id]
    assert [(entry.kind.value, entry.by, entry.version) for entry in about] == [
        ("text_approved", "person", 1),
        ("run_started", "person", None),
        ("text_refined", "program", 2),
        ("run_started", "person", None),
        ("text_approved", "person", 2),
        ("text_picked", "person", 3),
    ]


def test_picking_needs_the_newest_version_and_an_option_that_exists(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    _offer(platform, text, "emails.0.subject")
    _edit(platform, text, lambda d: d["emails"][0].update(subject="My subject"))
    (offer,) = _about(platform, text).offers
    assert (offer.now, offer.changed) == ("My subject", True)
    ids = (ME, view.campaign.id, text.item.id)
    with pytest.raises(ConflictError, match="Version 2 was saved"):
        platform.refine.pick(*ids, offer.options.id, option=0, base=1)
    with pytest.raises(NotFoundError, match="no option 7"):
        platform.refine.pick(*ids, offer.options.id, option=7, base=2)
    with pytest.raises(NotFoundError, match="Options 'opt-1' not found"):
        platform.refine.pick(*ids, "opt-1", option=0, base=2)
    assert platform.refine.pick(*ids, offer.options.id, option=0, base=2).version.number == 3


def test_an_option_that_is_the_text_already_makes_no_version(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    _offer(platform, text, "emails.0.subject")
    (offer,) = _about(platform, text).offers
    first = offer.options.options.options[0]
    _edit(platform, text, lambda d: d["emails"][0].update(subject=first))
    picked = platform.refine.pick(
        ME, view.campaign.id, text.item.id, offer.options.id, option=0, base=2
    )
    assert picked.version.number == 2
    assert _about(platform, text).offers == ()


# --------------------------------------------------------------------------- #
# Crashes, tenants, deletion
# --------------------------------------------------------------------------- #
def test_a_crash_before_the_result_was_taken_over_loses_nothing(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    monkeypatch.setattr(platform.runs, "_listeners", [])  # the process died there
    _refine(platform, text, "emails.1")
    for _ in range(3):
        assert _text(platform, view).version.number == 2
    _offer(platform, _text(platform, view), "name")
    for _ in range(3):
        assert len(_about(platform, text).offers) == 1


def test_another_tenant_sees_and_changes_nothing(platform: Platform) -> None:
    view = _generated(platform)
    text = _text(platform, view)
    _offer(platform, text, "name")
    (offer,) = _about(platform, text).offers
    ids = (OTHER, view.campaign.id, text.item.id)
    for forbidden in (
        lambda: platform.refine.about(*ids),
        lambda: platform.refine.refine(*ids, base=1, part="", instruction="x"),
        lambda: platform.refine.offer(*ids, base=1, part="name"),
        lambda: platform.refine.pick(*ids, offer.options.id, option=0, base=1),
        lambda: platform.refine.dismiss(*ids, offer.options.id),
    ):
        with pytest.raises(NotFoundError):
            forbidden()
    store = OptionStore(platform._database)
    assert store.of_item(OTHER, text.item.id) == []
    assert store.of_run(OTHER, offer.options.run_id) is None
    with pytest.raises(NotFoundError):
        store.get(OTHER, text.item.id, offer.options.id)
    with pytest.raises(ConflictError):
        store.decide(OTHER, offer.options.id, ProposalState.DISMISSED)
    assert len(_about(platform, text).offers) == 1


def test_forgetting_a_scope_forgets_its_options(platform: Platform) -> None:
    from campaign_forge.storage import CampaignStore

    view = _generated(platform)
    text = _text(platform, view)
    _offer(platform, text, "name")
    CampaignStore(platform._database).delete_scope(OTHER)
    store = OptionStore(platform._database)
    assert len(store.of_item(ME, text.item.id)) == 1
    CampaignStore(platform._database).delete_scope(ME)
    assert store.of_item(ME, text.item.id) == []
