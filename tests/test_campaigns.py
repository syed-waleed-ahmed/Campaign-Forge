"""Campaigns: planning, generating, adopting outputs, editing, comparing and exporting."""

from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.cli import main as cli_main
from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, Scope
from campaign_forge.domain.campaign import BriefDraft, CampaignStatus, VersionOrigin
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    CapacityError,
    ConfigurationError,
    ConflictError,
    IncompleteBriefError,
    InvalidEditError,
    NotFoundError,
    ProviderAuthError,
    RateLimitedError,
    StorageError,
)
from campaign_forge.orchestration import RunRecord, RunStatus
from campaign_forge.providers import FakeProvider
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import CampaignView, Content, field_limits
from campaign_forge.services.compare import compare
from campaign_forge.storage import CampaignStore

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
    }
    return Platform(
        Settings(_env_file=None, **{**values, **settings}),  # type: ignore[call-arg]
        background=background,
    )


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    """Runs finish before ``generate`` returns."""
    built = _platform(tmp_path)
    yield built
    built.close()


@pytest.fixture
def live(tmp_path: Path) -> Iterator[Platform]:
    """Runs execute in the background, as in the server."""
    built = _platform(tmp_path, background=True)
    yield built
    built.close()


def _fail(platform: Platform, *failures: Exception) -> None:
    """The next model calls fail in this order; the calls after them work."""
    provider = FakeProvider(offline_responder, failures=list(failures))
    platform.engine.router.add_provider("fake", provider)


def _new(platform: Platform, brief: BriefDraft = BRIEF, workflow: str = "email-sequence") -> str:
    return platform.campaigns.create(ME, name="Summer", workflow=workflow, brief=brief).id


def _generate(platform: Platform, campaign_id: str) -> CampaignView:
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.generate(ME, campaign_id, revision=revision)
    return platform.campaigns.view(ME, campaign_id)


def _email(view: CampaignView) -> Content:
    return next(c for c in view.content if c.item.name == "email")


def _versions(view: CampaignView) -> dict[str, int]:
    return {c.item.name: c.version.number for c in view.content}


@pytest.fixture
def generated(platform: Platform) -> CampaignView:
    return _generate(platform, _new(platform))


# --------------------------------------------------------------------------- #
# Planning
# --------------------------------------------------------------------------- #
def test_types_are_the_workflows_that_need_only_a_brief_and_deliver_content(
    platform: Platform,
) -> None:
    types = {t.id: [d.name for d in t.deliverables] for t in platform.campaigns.types()}
    assert types["full-campaign"] == ["plan", "copy", "ads", "social", "email", "visuals"]
    assert types["email-sequence"] == ["email", "copy"]
    # No content to publish, content without a contract, or sources needed:
    assert not {"competitor-report", "classic-campaign", "content-repurpose"} & set(types)


def test_a_draft_can_be_saved_with_gaps_and_changed(platform: Platform) -> None:
    campaigns = platform.campaigns
    draft = BriefDraft(product_name=" EcoSip ", channels=["email", "Email", " "])
    assert (draft.product_name, draft.channels) == ("EcoSip", ["email"])
    campaign_id = _new(platform, draft)
    assert draft.missing() == ["product_description", "target_audience", "goal", "tone"]
    changed = campaigns.update(ME, campaign_id, revision=1, brief=BRIEF)
    assert (changed.name, changed.workflow, changed.revision) == ("Summer", "email-sequence", 2)
    assert changed.brief.missing() == []
    with pytest.raises(ConflictError):
        campaigns.update(ME, campaign_id, revision=1, name="Autumn")


@pytest.mark.parametrize(
    "change", [{"workflow": "competitor-report"}, {"workflow": "nope"}, {"skip_steps": ("copy",)}]
)
def test_a_change_that_makes_no_sense_is_refused(
    platform: Platform, change: dict[str, Any]
) -> None:
    campaign_id = _new(platform)
    with pytest.raises(ConfigurationError):
        platform.campaigns.update(ME, campaign_id, revision=1, **change)
    assert platform.campaigns.view(ME, campaign_id).campaign.revision == 1


def test_another_type_drops_the_steps_that_were_skipped_in_the_old_one(platform: Platform) -> None:
    campaign_id = _new(platform, workflow="full-campaign")
    campaigns = platform.campaigns
    skipped = campaigns.update(ME, campaign_id, revision=1, skip_steps=("ads", "visuals"))
    assert skipped.skip_steps == ("ads", "visuals")
    assert campaigns.update(ME, campaign_id, revision=2, name="B").skip_steps == ("ads", "visuals")
    assert campaigns.update(ME, campaign_id, revision=3, workflow="ad-pack").skip_steps == ()


def test_the_plan_shows_what_this_brief_needs(platform: Platform) -> None:
    campaigns = platform.campaigns
    brief = BRIEF.model_copy(update={"channels": ["instagram"]})
    campaign_id = _new(platform, brief, "full-campaign")
    campaigns.update(ME, campaign_id, revision=1, skip_steps=("ads",))
    plan = campaigns.plan(ME, campaign_id)
    assert {s.id: s.status for s in plan.steps if s.status != "runs"} == {
        "ads": "skipped",
        "email": "not_needed",
        "brand_check": "not_needed",
    }
    assert [d.name for d in plan.deliverables] == ["plan", "copy", "social", "visuals"]
    view = _generate(platform, campaign_id)
    assert view.run is not None and view.run.record is not None
    assert view.run.record.llm_calls == plan.expected_calls < plan.max_calls
    assert {c.item.name for c in view.content} == {d.name for d in plan.deliverables}


def test_a_plan_needs_a_complete_brief(platform: Platform) -> None:
    campaign_id = _new(platform, BriefDraft(product_name="EcoSip"))
    for call in (
        lambda: platform.campaigns.plan(ME, campaign_id),
        lambda: platform.campaigns.generate(ME, campaign_id, revision=1),
    ):
        with pytest.raises(IncompleteBriefError) as caught:
            call()
        assert "goal: missing" in caught.value.problems
    assert platform.campaigns.view(ME, campaign_id).run is None


# --------------------------------------------------------------------------- #
# Generating and adopting
# --------------------------------------------------------------------------- #
def test_a_finished_run_fills_the_campaign(generated: CampaignView) -> None:
    assert generated.campaign.status is CampaignStatus.PLANNED
    assert generated.run is not None
    assert (generated.run.status, generated.run.run.settled) == ("completed", True)
    assert _versions(generated) == {"email": 1, "copy": 1}
    email = _email(generated)
    assert email.title == "Email sequence"
    assert email.version.origin is VersionOrigin.GENERATED
    assert email.version.simulated and not email.outdated


def test_only_the_approved_plan_runs(platform: Platform) -> None:
    campaign_id = _new(platform)
    platform.campaigns.update(ME, campaign_id, revision=1, name="Changed since")
    with pytest.raises(ConflictError, match="Check the plan"):
        platform.campaigns.generate(ME, campaign_id, revision=1)
    assert platform.campaigns.view(ME, campaign_id).run is None


def test_a_second_run_adds_versions_and_keeps_edits(
    platform: Platform, generated: CampaignView
) -> None:
    email = _email(generated)
    edited = _edit(platform, generated, subject="Mine")
    assert edited.version.number == 2
    again = _generate(platform, generated.campaign.id)
    assert _versions(again) == {"email": 3, "copy": 2}
    texts = platform.campaigns.versions(ME, generated.campaign.id, email.item.id)
    assert [v.origin.value for v in texts] == ["generated", "edited", "generated"]


def test_a_crash_before_the_outputs_were_taken_over_loses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _platform(tmp_path)
    campaign_id = _new(first)

    def crash(*_: object, **__: object) -> None:
        raise StorageError("The process died here.")

    with monkeypatch.context() as patch:
        patch.setattr(CampaignStore, "adopt", crash)
        first.campaigns.generate(ME, campaign_id, revision=1)
    first.close()
    second = _platform(tmp_path)
    try:
        for _ in range(3):  # reading it again changes nothing
            view = second.campaigns.view(ME, campaign_id)
            assert _versions(view) == {"email": 1, "copy": 1}
        assert view.run is not None and view.run.status == "completed"
    finally:
        second.close()


def test_a_listener_that_fails_does_not_fail_the_run(
    platform: Platform, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(record: RunRecord) -> None:
        raise RuntimeError("boom")

    platform.runs.when_executed(explode)
    view = _generate(platform, _new(platform))
    assert view.run is not None and view.run.status == "completed" and view.run.error is None


def test_a_run_that_was_not_started_by_a_campaign_is_left_alone(platform: Platform) -> None:
    platform.start_campaign(ME, "email-sequence", {"brief": BRIEF.brief()})
    assert platform.campaigns.page(ME, limit=10) == ([], None)


def test_finished_texts_appear_while_the_run_goes_on(live: Platform) -> None:
    """Also: nothing else can start meanwhile, and a cancel keeps what is there."""
    reached, go = threading.Event(), threading.Event()

    def respond(request: Any) -> str:
        if "email" in request.messages[0].content.lower().split("\n")[0]:
            reached.set()
            go.wait(20)
        return offline_responder(request)

    live.engine.router.add_provider("fake", FakeProvider(respond))
    campaigns = live.campaigns
    campaign_id = _new(live)
    campaigns.generate(ME, campaign_id, revision=1)
    assert reached.wait(20)
    view = campaigns.view(ME, campaign_id)
    assert view.run is not None
    assert (view.run.status, view.run.running) == ("running", True)
    assert _versions(view) == {"copy": 1}
    ((line,), _) = campaigns.page(ME, limit=5)
    assert (line.run_status, line.items) == ("running", 1)
    for call in (campaigns.generate, campaigns.resume):
        extra = {"revision": 1} if call == campaigns.generate else {}
        with pytest.raises(ConflictError, match="is running"):
            call(ME, campaign_id, **extra)
    campaigns.cancel(ME, campaign_id)
    go.set()
    assert live.runs.wait(20)
    view = campaigns.view(ME, campaign_id)
    assert view.run is not None and view.run.status == "cancelled"
    assert _versions(view) == {"copy": 1}
    with pytest.raises(ConflictError, match="nothing to cancel"):
        campaigns.cancel(ME, campaign_id)
    # And a cancelled run does not stand in the way of the next one.
    campaigns.generate(ME, campaign_id, revision=1)
    assert live.runs.wait(20)
    assert _versions(campaigns.view(ME, campaign_id)) == {"copy": 2, "email": 1}


def test_a_paused_run_is_resumed_or_cancelled(platform: Platform) -> None:
    campaigns = platform.campaigns
    campaign_id = _new(platform)
    _fail(platform, RateLimitedError("slow down", retry_after=5.0))
    view = _generate(platform, campaign_id)
    assert view.run is not None and view.run.status == "paused"
    assert view.run.can_resume and view.run.can_cancel
    with pytest.raises(ConflictError, match="paused"):
        campaigns.generate(ME, campaign_id, revision=1)
    campaigns.resume(ME, campaign_id)
    view = campaigns.view(ME, campaign_id)
    assert view.run is not None and view.run.status == "completed"
    assert _versions(view) == {"email": 1, "copy": 1}
    with pytest.raises(ConflictError, match="cannot be resumed"):
        campaigns.resume(ME, campaign_id)


def test_a_failed_run_can_be_repeated_from_the_start(platform: Platform) -> None:
    campaign_id = _new(platform)
    _fail(platform, ProviderAuthError("bad key", provider="fake"))
    view = _generate(platform, campaign_id)
    assert view.run is not None and view.run.status == "failed" and view.run.can_resume
    assert _versions(_generate(platform, campaign_id)) == {"email": 1, "copy": 1}


def test_a_run_that_was_interrupted_can_go_on(tmp_path: Path) -> None:
    """The process died during the run: its record still says that it is running."""
    first = _platform(tmp_path)
    campaign_id = _new(first)
    _fail(first, RateLimitedError("slow down", retry_after=5.0))
    view = _generate(first, campaign_id)
    assert view.run is not None and view.run.record is not None
    record = view.run.record
    record.status = RunStatus.RUNNING
    first.engine.store.save(record)
    first.close()
    second = _platform(tmp_path)
    try:
        view = second.campaigns.view(ME, campaign_id)
        assert view.run is not None and view.run.status == "interrupted"
        ((line,), _) = second.campaigns.page(ME, limit=5)
        assert line.run_status == "interrupted"
        second.campaigns.resume(ME, campaign_id)
        assert _versions(second.campaigns.view(ME, campaign_id)) == {"email": 1, "copy": 1}
    finally:
        second.close()


def test_a_run_that_never_started_can_be_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process died between the note of the run and its first checkpoint."""
    first = _platform(tmp_path)
    campaign_id = _new(first)
    monkeypatch.setattr(first.runs, "start", lambda *_, **__: "never")
    first.campaigns.generate(ME, campaign_id, revision=1)
    first.close()
    second = _platform(tmp_path)
    try:
        view = second.campaigns.view(ME, campaign_id)
        assert view.run is not None
        assert (view.run.status, view.run.can_resume) == ("failed", False)
        assert "nothing was generated" in str(view.run.error)
        assert _versions(_generate(second, campaign_id)) == {"email": 1, "copy": 1}
    finally:
        second.close()


def test_a_server_at_capacity_leaves_the_campaign_as_it_was(live: Platform) -> None:
    live.runs.max_active = 0
    campaign_id = _new(live)
    before = live.campaigns.view(ME, campaign_id)
    with pytest.raises(CapacityError):
        live.campaigns.generate(ME, campaign_id, revision=1)
    after = live.campaigns.view(ME, campaign_id)
    assert (after.run, after.campaign.status) == (None, before.campaign.status)


def test_a_refused_new_run_leaves_the_failed_one_as_it_was(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failed run can still go on, and its texts are found also after a crash."""
    campaign_id = _new(platform)
    _fail(platform, ProviderAuthError("bad key", provider="fake"))
    failed = _generate(platform, campaign_id).run

    def full(*_: Any, **__: Any) -> str:
        raise CapacityError("Too many runs.")

    with monkeypatch.context() as patch:
        patch.setattr(platform.runs, "start", full)
        with pytest.raises(CapacityError):
            _generate(platform, campaign_id)
    assert platform.campaigns.view(ME, campaign_id).run == failed
    platform.runs._listeners.clear()  # as if the process died before the texts were taken over
    platform.campaigns.resume(ME, campaign_id)
    assert _versions(platform.campaigns.view(ME, campaign_id)) == {"email": 1, "copy": 1}


def test_the_list_counts_the_texts_that_it_takes_over(platform: Platform) -> None:
    """After a crash the list may be the first page that is opened."""
    platform.runs._listeners.clear()
    campaign_id = _new(platform)
    platform.campaigns.generate(ME, campaign_id, revision=1)
    ((line,), _) = platform.campaigns.page(ME, limit=5)
    assert (line.run_status, line.items) == ("completed", 2)


def test_a_damaged_run_record_does_not_hide_the_texts(tmp_path: Path) -> None:
    platform = _platform(tmp_path)
    try:
        campaign_id = _generate(platform, _new(platform)).campaign.id
        (path,) = (p for p in (tmp_path / "runs").rglob("run-*.json") if "summary" not in p.name)
        path.write_text("{", encoding="utf-8")
        view = platform.campaigns.view(ME, campaign_id)
        assert view.run is not None and view.run.record is None and view.run.error
        assert _versions(view) == {"email": 1, "copy": 1}
        assert _versions(_generate(platform, campaign_id)) == {"email": 2, "copy": 2}
    finally:
        platform.close()


# --------------------------------------------------------------------------- #
# Editing
# --------------------------------------------------------------------------- #
def _edit(
    platform: Platform, view: CampaignView, *, base: int | None = None, **fields: Any
) -> Content:
    """Change fields of the first email."""
    current = platform.campaigns.content(ME, view.campaign.id, _email(view).item.id)
    data = json.loads(json.dumps(current.version.artifact.data))
    data["emails"][0].update(fields)
    return platform.campaigns.edit(
        ME,
        view.campaign.id,
        current.item.id,
        base=current.version.number if base is None else base,
        data=data,
    )


def test_an_edit_is_a_new_version_and_the_old_one_stays(
    platform: Platform, generated: CampaignView
) -> None:
    old = _email(generated).version
    edited = _edit(platform, generated, subject="A subject of my own")
    assert (edited.version.number, edited.newest) == (2, 2)
    assert edited.version.origin is VersionOrigin.EDITED
    assert edited.version.artifact.data["emails"][0]["subject"] == "A subject of my own"
    assert edited.version.simulated  # most of the text is still the demo's
    first = platform.campaigns.content(ME, generated.campaign.id, edited.item.id, 1)
    assert first.version == old and first.newest == 2


def test_a_risky_claim_is_noted_at_its_field(platform: Platform, generated: CampaignView) -> None:
    assert _email(generated).notes() == []
    edited = _edit(platform, generated, body="Guaranteed to last. Our bottle is biodegradable.")
    notes = edited.notes()
    assert [(n.source, n.path, n.quote) for n in notes] == [
        ("claim", "emails.0.body", "Guaranteed"),
        ("claim", "emails.0.body", "biodegradable"),
    ]
    assert all(n.message for n in notes)
    # The notes belong to a version: the one before the edit has none.
    first = platform.campaigns.content(ME, generated.campaign.id, edited.item.id, 1)
    assert first.notes() == []


def test_an_edit_that_changes_nothing_makes_no_version(
    platform: Platform, generated: CampaignView
) -> None:
    assert _edit(platform, generated).version.number == 1


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"subject": "x" * 151}, "emails.0.subject: String should have at most 150 characters"),
        ({"body": "  "}, "emails.0.body: String should have at least 1 character"),
        ({"send_day": 61}, "emails.0.send_day: Input should be less than or equal to 60"),
        ({"subjct": "typo"}, "emails[].subjct: unknown field"),
    ],
)
def test_an_edit_over_a_limit_is_refused_and_saves_nothing(
    platform: Platform, generated: CampaignView, fields: dict[str, Any], problem: str
) -> None:
    with pytest.raises(InvalidEditError) as caught:
        _edit(platform, generated, **fields)
    assert caught.value.problems == [problem]
    assert _email(platform.campaigns.view(ME, generated.campaign.id)).newest == 1


def test_a_stale_edit_or_restore_is_refused(platform: Platform, generated: CampaignView) -> None:
    edited = _edit(platform, generated, subject="Theirs")
    with pytest.raises(ConflictError, match="Version 2 was saved"):
        _edit(platform, generated, base=1, subject="Mine")
    with pytest.raises(ConflictError, match="Version 2 was saved"):
        platform.campaigns.restore(ME, generated.campaign.id, edited.item.id, number=1, base=1)
    assert _email(platform.campaigns.view(ME, generated.campaign.id)).version == edited.version


def test_restoring_adds_the_old_text_as_the_newest_version(
    platform: Platform, generated: CampaignView
) -> None:
    edited = _edit(platform, generated, subject="Mine")
    ids = (ME, generated.campaign.id, edited.item.id)
    restored = platform.campaigns.restore(*ids, number=1, base=2).version
    assert (restored.number, restored.restored_from) == (3, 1)
    assert restored.artifact == _email(generated).version.artifact
    # The newest text already is version 1's, so restoring it again adds nothing.
    assert platform.campaigns.restore(*ids, number=1, base=3).version == restored
    with pytest.raises(NotFoundError):
        platform.campaigns.restore(*ids, number=9, base=3)


def test_a_changed_brief_marks_the_content_until_it_is_changed_back(
    platform: Platform, generated: CampaignView
) -> None:
    campaigns, campaign_id = platform.campaigns, generated.campaign.id
    other = BRIEF.model_copy(update={"tone": "formal"})
    campaigns.update(ME, campaign_id, revision=1, brief=other)
    assert [c.outdated for c in campaigns.view(ME, campaign_id).content] == [True, True]
    ((line,), _) = campaigns.page(ME, limit=5)
    assert (line.items, line.outdated) == (2, 2)
    campaigns.update(ME, campaign_id, revision=2, brief=BRIEF)
    assert [c.outdated for c in campaigns.view(ME, campaign_id).content] == [False, False]
    campaigns.update(ME, campaign_id, revision=3, brief=other)
    assert [c.outdated for c in _generate(platform, campaign_id).content] == [False, False]


def test_the_limits_of_an_email_come_from_its_contract() -> None:
    limits = field_limits("content.email_sequence@1")
    assert (limits["subject"].max, limits["subject"].recommended) == (150, 60)
    assert (limits["preview_text"].max, limits["preview_text"].recommended) == (200, 90)
    assert (limits["body"].max, limits["body"].recommended) == (4000, None)
    assert "send_day" not in limits
    assert field_limits("content.ads@1") == {}


# --------------------------------------------------------------------------- #
# Comparing
# --------------------------------------------------------------------------- #
def _mail(subject: str, day: int, body: str) -> dict[str, Any]:
    return {"subject": subject, "send_day": day, "body": body, "warnings": ["computed"]}


def test_compare_shows_the_words_that_changed() -> None:
    old = {"name": "Launch", "emails": [_mail("Keep it cold", 0, "Buy the bottle today.")]}
    new = {"name": "Launch", "emails": [_mail("Keep it cold", 0, "Buy the new bottle.")]}
    difference = compare(old, new)
    assert difference.same == 3
    (change,) = difference.changes
    assert (change.path, change.change) == ("emails.0.body", "changed")
    assert [(s.op, s.text) for s in change.segments] == [
        ("same", "Buy the "),
        ("removed", "bottle today."),
        ("added", "new bottle."),
    ]


def test_compare_follows_an_email_that_moved() -> None:
    first, second = _mail("One", 0, "The first letter."), _mail("Two", 3, "The second letter.")
    moved = {**first, "send_day": 5}
    (change,) = compare({"emails": [first, second]}, {"emails": [second, moved]}).changes
    assert (change.path, change.change) == ("emails.1.send_day", "changed")


def test_compare_names_added_and_removed_fields_and_items() -> None:
    one, two = _mail("One", 0, "The first letter."), _mail("Two", 3, "The second letter.")
    added = compare({"emails": [one]}, {"emails": [one, two]})
    assert {(c.path, c.change) for c in added.changes} == {
        ("emails.1.subject", "added"),
        ("emails.1.send_day", "added"),
        ("emails.1.body", "added"),
    }
    removed = compare({"emails": [one, two]}, {"emails": [two]})
    assert {(c.path, c.change) for c in removed.changes} == {
        ("emails.0.subject", "removed"),
        ("emails.0.send_day", "removed"),
        ("emails.0.body", "removed"),
    }
    assert [c.change for c in compare({"note": ""}, {"note": "x"}).changes] == ["added"]
    assert compare({"day": 0, "note": ""}, {"day": 0}).same == 1


def test_a_rewritten_item_is_a_change_and_not_a_new_one() -> None:
    difference = compare({"headlines": ["Cold all day"]}, {"headlines": ["Ice for hours"]})
    assert [(c.path, c.change) for c in difference.changes] == [("headlines.0", "changed")]


def test_versions_are_compared_by_number(platform: Platform, generated: CampaignView) -> None:
    edited = _edit(platform, generated, subject="Mine")
    ids = (ME, generated.campaign.id, edited.item.id)
    result = platform.campaigns.compare(*ids, old=1, new=2)
    assert (result.old.number, result.new.number) == (1, 2)
    assert [c.path for c in result.difference.changes] == ["emails.0.subject"]


# --------------------------------------------------------------------------- #
# Exporting
# --------------------------------------------------------------------------- #
def test_an_export_has_the_brief_and_the_newest_texts(
    platform: Platform, generated: CampaignView
) -> None:
    _edit(platform, generated, subject="A subject of my own")
    campaigns, campaign_id = platform.campaigns, generated.campaign.id
    markdown = campaigns.export(ME, campaign_id, "md")
    assert (markdown.filename, markdown.media_type) == ("summer.md", "text/markdown")
    assert markdown.text.startswith("> SIMULATED")
    assert "# Summer" in markdown.text and "- **Channels:** instagram, email" in markdown.text
    assert "### Email 1: A subject of my own" in markdown.text
    assert "_Version 2, edited on" in markdown.text
    page = campaigns.export(ME, campaign_id, "html").text
    assert "<h1>Summer</h1>" in page and "A subject of my own" in page
    assert '<p class="notice">SIMULATED' in page and page.count("SIMULATED") == 1
    data = json.loads(campaigns.export(ME, campaign_id, "json").text)
    assert data["simulated"] is True
    assert data["campaign"]["brief"] == BRIEF.model_dump()
    email = next(c for c in data["content"] if c["name"] == "email")
    assert (email["version"], email["origin"]) == (2, "edited")
    assert email["data"]["emails"][0]["subject"] == "A subject of my own"


def test_an_export_cannot_carry_markup_of_the_user_or_the_model(
    platform: Platform, generated: CampaignView
) -> None:
    attack = "<script>alert(1)</script>"
    campaigns, campaign_id = platform.campaigns, generated.campaign.id
    campaigns.update(
        ME,
        campaign_id,
        revision=1,
        name=f"A {attack}",
        brief=BRIEF.model_copy(update={"goal": f"one\n# {attack}"}),
    )
    _edit(platform, generated, body=attack, subject=attack)
    page = campaigns.export(ME, campaign_id, "html").text
    assert "<script" not in page and page.count("<h1>") == 1


def test_a_campaign_without_content_has_nothing_to_export(platform: Platform) -> None:
    with pytest.raises(ConflictError, match="no content"):
        platform.campaigns.export(ME, _new(platform), "md")


# --------------------------------------------------------------------------- #
# Tenants
# --------------------------------------------------------------------------- #
def test_a_campaign_belongs_to_its_tenant(platform: Platform, generated: CampaignView) -> None:
    campaigns, campaign_id = platform.campaigns, generated.campaign.id
    item_id = _email(generated).item.id
    data = _email(generated).version.artifact.data
    calls: list[Any] = [
        lambda: campaigns.view(OTHER, campaign_id),
        lambda: campaigns.plan(OTHER, campaign_id),
        lambda: campaigns.update(OTHER, campaign_id, revision=1, name="Mine"),
        lambda: campaigns.generate(OTHER, campaign_id, revision=1),
        lambda: campaigns.resume(OTHER, campaign_id),
        lambda: campaigns.cancel(OTHER, campaign_id),
        lambda: campaigns.content(OTHER, campaign_id, item_id),
        lambda: campaigns.versions(OTHER, campaign_id, item_id),
        lambda: campaigns.compare(OTHER, campaign_id, item_id, old=1, new=1),
        lambda: campaigns.edit(OTHER, campaign_id, item_id, base=1, data=data),
        lambda: campaigns.restore(OTHER, campaign_id, item_id, number=1, base=1),
        lambda: campaigns.export(OTHER, campaign_id, "md"),
    ]
    for call in calls:
        with pytest.raises(NotFoundError):
            call()
    assert campaigns.page(OTHER, limit=10) == ([], None)
    with pytest.raises(NotFoundError, match="no run"):
        campaigns.resume(ME, _new(platform))


def test_forget_deletes_campaigns_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    platform = _platform(tmp_path)
    _generate(platform, _new(platform))
    theirs = BriefDraft(product_name="Theirs")
    platform.campaigns.create(OTHER, name="Theirs", workflow="ad-pack", brief=theirs)
    platform.memory.add_document(ME, kind="note", title="Survey", text="Commuters like cold water.")
    platform.close()
    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    monkeypatch.setenv("CF_PROVIDER", "fake")
    shutil.rmtree(tmp_path / "runs")
    assert cli_main(["memory", "forget"]) == 1
    assert "1 saved campaigns" in " ".join(capsys.readouterr().out.split())
    assert cli_main(["memory", "forget", "--yes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["campaigns"] == 1
    for file in tmp_path.glob("memory.db*"):  # not even in the space of the deleted rows
        assert b"commuters" not in file.read_bytes().lower()
    again = _platform(tmp_path)
    try:
        assert again.campaigns.page(ME, limit=5) == ([], None)
        assert len(again.campaigns.page(OTHER, limit=5)[0]) == 1
    finally:
        again.close()


def test_outputs_without_a_contract_for_content_stay_with_the_run(
    platform: Platform,
) -> None:
    view = _generate(platform, _new(platform, workflow="full-campaign"))
    assert view.run is not None and view.run.record is not None
    outputs: dict[str, Artifact] = view.run.record.outputs()
    assert "report" in outputs and "report" not in _versions(view)
