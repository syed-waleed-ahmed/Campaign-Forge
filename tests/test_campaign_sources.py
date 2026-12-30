"""The sources of a campaign: what is stored, and which steps of the next run they reach."""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from campaign_forge.core import AgentRegistry, InputSpec
from campaign_forge.domain import Basis
from campaign_forge.domain.activity import ActivityKind
from campaign_forge.domain.campaign import Campaign, VersionOrigin, changed_settings
from campaign_forge.domain.campaign_sources import (
    MAX_SOURCE_URL_CHARS,
    MAX_TITLE_CHARS,
    CampaignSource,
    SourceDraft,
    bundle_of,
)
from campaign_forge.domain.sources import (
    MAX_ORIGIN_CHARS,
    MAX_SOURCE_CHARS,
    MAX_SOURCES,
    SOURCES_KIND,
    Room,
    SourceBundle,
    SourceDocument,
    readings,
    shares,
)
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    CapacityError,
    ConfigurationError,
    ConflictError,
    InvalidAddressError,
    NotFoundError,
)
from campaign_forge.orchestration.definition import WorkflowDefinition
from campaign_forge.orchestration.templates import get_template
from campaign_forge.providers import BUILTIN_PROFILES, CompletionRequest, FakeProvider
from campaign_forge.services import Platform
from campaign_forge.services.backup import create_backup, restore_backup
from campaign_forge.services.campaigns import CampaignView
from campaign_forge.services.reuse import (
    Behind,
    outdated_by,
    what_is_behind,
    what_is_behind_steps,
)
from campaign_forge.storage import MIGRATIONS, CampaignStore, Database, SourceStore
from campaign_forge.tools import bundle_evidence

from .orchestration_helpers import TEXT_KIND, make_agent, workflow
from .orchestration_helpers import step as a_step
from .test_campaigns import BRIEF, ME, OTHER, _generate, _new, _platform, _versions

INTERVIEW = SourceDraft(
    title="Interview with a customer",
    text="I carry two bottles, because the old one leaks in my bag.\n\nI would pay for one.",
    url="https://example.org/interview",
    dated=date(2026, 5, 3),
)
NOTES = SourceDraft(title="Survey", text="40 of 60 people drink coffee on the way to work.")


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = _platform(tmp_path)
    yield built
    built.close()


def _revision(platform: Platform, campaign_id: str) -> int:
    return platform.campaigns.view(ME, campaign_id).campaign.revision


def _drafts(platform: Platform, campaign_id: str) -> list[SourceDraft]:
    lines = platform.sources.view(ME, campaign_id).lines
    fields = ("title", "text", "url", "dated")
    return [SourceDraft(**{f: getattr(line.source, f) for f in fields}) for line in lines]


def _runs(platform: Platform, campaign_id: str) -> set[str]:
    plan = platform.campaigns.plan(ME, campaign_id)
    return {step.id for step in plan.steps if step.status == "runs"}


def _reached(definition: WorkflowDefinition, steps: set[str]) -> set[str]:
    """The steps that read the sources, and all that depend on them."""
    readers = {s.id for s in definition.steps if "input:sources" in s.inputs.values()}
    assert readers
    return {s for s in steps if s in readers or readers & definition.ancestors({s})}


# --------------------------------------------------------------------------- #
# What is stored
# --------------------------------------------------------------------------- #
def test_sources_are_added_changed_and_removed(platform: Platform) -> None:
    campaign_id = _new(platform)
    sources = platform.sources
    sources.add(ME, campaign_id, INTERVIEW)
    sources.add(ME, campaign_id, NOTES)
    assert _drafts(platform, campaign_id) == [INTERVIEW, NOTES]
    first, second = (line.source for line in sources.view(ME, campaign_id).lines)
    # A run reads them, so each change is one of the campaign.
    assert _revision(platform, campaign_id) == 3

    changed = NOTES.model_copy(update={"text": "41 of 60 people."})
    sources.update(ME, campaign_id, second.id, changed, revision=1)
    assert _drafts(platform, campaign_id) == [INTERVIEW, changed]
    view = sources.view(ME, campaign_id)
    assert (view.lines[1].source.revision, view.campaign.revision) == (2, 4)
    sources.update(ME, campaign_id, second.id, changed, revision=2)  # nothing new
    view = sources.view(ME, campaign_id)
    assert (view.lines[1].source.revision, view.campaign.revision) == (2, 4)

    sources.remove(ME, campaign_id, first.id, revision=1)
    assert _drafts(platform, campaign_id) == [changed]
    log, _ = platform.reviews.activity(ME, campaign_id, limit=10)
    assert [(entry.kind, entry.note) for entry in log if entry.kind.value.startswith("source")] == [
        (ActivityKind.SOURCE_REMOVED, INTERVIEW.title),
        (ActivityKind.SOURCE_CHANGED, NOTES.title),
        (ActivityKind.SOURCE_ADDED, NOTES.title),
        (ActivityKind.SOURCE_ADDED, INTERVIEW.title),
    ]


def test_a_change_of_what_somebody_else_changed_is_refused(platform: Platform) -> None:
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, NOTES)
    (line,) = platform.sources.view(ME, campaign_id).lines
    newer = NOTES.model_copy(update={"title": "Survey of May"})
    platform.sources.update(ME, campaign_id, line.source.id, newer, revision=1)
    with pytest.raises(ConflictError, match="Survey of May"):
        platform.sources.update(ME, campaign_id, line.source.id, NOTES, revision=1)
    with pytest.raises(ConflictError):
        platform.sources.remove(ME, campaign_id, line.source.id, revision=1)
    assert _drafts(platform, campaign_id) == [newer]
    platform.sources.remove(ME, campaign_id, line.source.id, revision=2)
    with pytest.raises(NotFoundError):
        platform.sources.remove(ME, campaign_id, line.source.id, revision=2)


def test_a_source_is_text_with_a_title_and_a_real_address(platform: Platform) -> None:
    campaign_id = _new(platform)
    draft = SourceDraft(title=" A\n title ", text="\r\n One\r\nTwo\r\n", url="  ")
    platform.sources.add(ME, campaign_id, draft)
    assert _drafts(platform, campaign_id) == [SourceDraft(title="A title", text="One\nTwo")]
    for url in ("example.org", "javascript:alert(1)", "https://me:secret@example.org/"):
        with pytest.raises(InvalidAddressError):
            platform.sources.add(ME, campaign_id, NOTES.model_copy(update={"url": url}))
    for wrong in (
        {"title": " ", "text": "a"},
        {"title": "a", "text": " \n"},
        {"title": "a" * (MAX_TITLE_CHARS + 1), "text": "a"},
        {"title": "a", "text": "a" * (MAX_SOURCE_CHARS + 1)},
    ):
        with pytest.raises(ValueError):
            SourceDraft.model_validate(wrong)


def test_there_is_a_limit_for_the_number(platform: Platform) -> None:
    campaign_id = _new(platform)
    for number in range(MAX_SOURCES):
        platform.sources.add(ME, campaign_id, SourceDraft(title=f"S{number}", text="x" * 20_000))
    with pytest.raises(CapacityError, match=f"already has {MAX_SOURCES} sources"):
        platform.sources.add(ME, campaign_id, NOTES)
    assert _revision(platform, campaign_id) == MAX_SOURCES + 1
    # As many and as long as they can be, a run can still read them.
    assert _generate(platform, campaign_id).content


def test_a_key_in_a_source_is_not_stored(tmp_path: Path) -> None:
    key = "signing-key-0123456789"
    with contextlib.closing(Database(tmp_path / "a.db", secrets=[key, "k-0123456"])) as database:
        campaign = CampaignStore(database).create(ME, name="A", workflow="ad-pack", brief=BRIEF)
        store = SourceStore(database)
        rest = "x" * (MAX_SOURCE_CHARS - 11)  # the mark is longer than the key
        draft = SourceDraft(title=f"The {key}", text=f"k-0123456 {rest}")
        source = store.add(ME, campaign.id, draft)
        assert (source.title, source.text) == ("The [REDACTED]", f"[REDACTED] {rest}")
        assert len(source.text) == MAX_SOURCE_CHARS


def test_a_source_that_a_removed_key_makes_too_long_is_refused(tmp_path: Path) -> None:
    """The mark can be longer than the key was. Nothing is cut for it: as with a brief, the
    person is told, and what is stored is never over a limit."""
    with contextlib.closing(Database(tmp_path / "a.db", secrets=["k-0123456"])) as database:
        campaign = CampaignStore(database).create(ME, name="A", workflow="ad-pack", brief=BRIEF)
        store = SourceStore(database)
        long = {
            "title": f"k-0123456 {'t' * (MAX_TITLE_CHARS - 10)}",
            "text": f"k-0123456 {'x' * (MAX_SOURCE_CHARS - 10)}",
            "url": f"https://example.org/k-0123456/{'u' * (MAX_SOURCE_URL_CHARS - 30)}",
        }
        for field, value in long.items():
            draft = SourceDraft.model_validate({**NOTES.model_dump(), field: value})
            with pytest.raises(ConfigurationError, match="too long"):
                store.add(ME, campaign.id, draft)
        assert store.all(ME, campaign.id) == []
        saved = store.add(ME, campaign.id, NOTES)
        longer = NOTES.model_copy(update={"text": long["text"]})
        with pytest.raises(ConfigurationError, match="too long"):
            store.update(ME, campaign.id, saved.id, longer, revision=1)
        assert store.all(ME, campaign.id) == [saved]
        assert CampaignStore(database).get(ME, campaign.id).revision == 2


def _entries(*drafts: SourceDraft) -> int:
    """How many entries the research makes of these sources when it reads them whole."""
    now = datetime(2026, 5, 3, tzinfo=UTC)
    sources = [
        CampaignSource(
            id=f"src-{number}",
            campaign_id="c",
            created_at=now,
            updated_at=now,
            **draft.model_dump(),
        )
        for number, draft in enumerate(drafts)
    ]
    return len({item.id for item in bundle_evidence(bundle_of(sources))})


@pytest.mark.parametrize(
    "first, change",
    [
        (INTERVIEW, {}),
        (INTERVIEW, {"dated": None}),
        (INTERVIEW, {"title": "A talk in May"}),
        (NOTES, {}),
        (NOTES, {"dated": date(2026, 5, 3)}),
    ],
)
def test_a_text_that_is_there_already_from_the_same_place_is_refused(
    platform: Platform, first: SourceDraft, change: dict[str, object]
) -> None:
    """The research tells the entries of its evidence apart by the text and by where it is
    from: the address, or the title where there is none. Two sources that are the same in
    both would be one entry of a request where the page lists two."""
    twin = first.model_copy(update=change)
    assert _entries(first, twin) == 1
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, first)
    with pytest.raises(ConflictError, match=f"has this text already.*{first.title}"):
        platform.sources.add(ME, campaign_id, twin)
    other = SourceDraft(title="Another one", text="Tea, mostly.")
    platform.sources.add(ME, campaign_id, other)
    mine, theirs = (line.source for line in platform.sources.view(ME, campaign_id).lines)
    with pytest.raises(ConflictError, match="has this text already"):
        platform.sources.update(ME, campaign_id, theirs.id, twin, revision=1)
    assert _drafts(platform, campaign_id) == [first, other]
    assert _revision(platform, campaign_id) == 3
    # It is no twin of itself: its day or its title can change.
    platform.sources.update(ME, campaign_id, mine.id, twin, revision=1)
    assert _drafts(platform, campaign_id) == [twin, other]


@pytest.mark.parametrize(
    "first, change",
    [
        (INTERVIEW, {"url": "https://example.org/another"}),
        (INTERVIEW, {"url": ""}),
        (INTERVIEW, {"text": "I carry one bottle."}),
        (NOTES, {"title": "Survey of May"}),
        (NOTES, {"url": "https://example.org/survey"}),
    ],
)
def test_the_same_text_from_another_place_is_another_entry(
    platform: Platform, first: SourceDraft, change: dict[str, object]
) -> None:
    asked = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", asked)
    second = first.model_copy(update=change)
    assert _entries(first, second) == 2
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, first)
    platform.sources.add(ME, campaign_id, second)
    _generate(platform, campaign_id)
    read = [
        request.messages[-1].content.count("] (user source) ")
        for request in asked.requests
        if request.metadata["agent"] == "audience_research"
        and request.metadata.get("phase") != "plan"
    ]
    assert read == [2]


# --------------------------------------------------------------------------- #
# It belongs to the campaign and to its owner
# --------------------------------------------------------------------------- #
def test_nobody_else_sees_or_changes_a_source(platform: Platform) -> None:
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    source_id = platform.sources.view(ME, campaign_id).lines[0].source.id
    theirs = platform.campaigns.create(OTHER, name="B", workflow="ad-pack", brief=BRIEF).id
    calls: list[Callable[[str], object]] = [
        lambda campaign: platform.sources.update(OTHER, campaign, source_id, NOTES, revision=1),
        lambda campaign: platform.sources.remove(OTHER, campaign, source_id, revision=1),
    ]
    for campaign in (campaign_id, theirs):
        for call in calls:
            with pytest.raises(NotFoundError):
                call(campaign)
    for call in (platform.sources.view, lambda s, c: platform.sources.add(s, c, NOTES)):
        with pytest.raises(NotFoundError):
            call(OTHER, campaign_id)
    assert platform.sources.view(OTHER, theirs).lines == ()
    assert _drafts(platform, campaign_id) == [INTERVIEW]


def test_a_copy_has_sources_of_its_own(platform: Platform) -> None:
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    _generate(platform, campaign_id)
    copy = platform.manager.duplicate(ME, campaign_id, texts=True)
    assert _drafts(platform, copy.id) == [INTERVIEW]
    assert not any(text.outdated for text in platform.campaigns.view(ME, copy.id).content)
    (line,) = platform.sources.view(ME, copy.id).lines
    platform.sources.remove(ME, copy.id, line.source.id, revision=1)
    assert _drafts(platform, campaign_id) == [INTERVIEW]
    assert all(text.outdated for text in platform.campaigns.view(ME, copy.id).content)


def test_an_export_of_the_campaign_has_no_source(platform: Platform) -> None:
    """An export goes to other people. The source was given to the research only."""
    campaign_id = _new(platform, workflow="full-campaign")
    platform.sources.add(ME, campaign_id, INTERVIEW)
    _generate(platform, campaign_id)
    for form in ("md", "html", "json"):
        text = platform.campaigns.export(ME, campaign_id, form).text
        assert "EcoSip" in text and "two bottles" not in text and INTERVIEW.title not in text


def test_what_is_replaced_or_removed_is_gone_from_the_file(tmp_path: Path) -> None:
    path = tmp_path / "campaigns.db"

    def found() -> bool:
        files = [file.read_bytes() for file in tmp_path.iterdir() if file.is_file()]
        return any(b"Zyxwquux" in content for content in files)

    secret = SourceDraft(title="Private", text="Zyxwquux " * 900)
    with contextlib.closing(Database(path)) as database:
        campaigns, store = CampaignStore(database), SourceStore(database)
        campaign = campaigns.create(ME, name="A", workflow="ad-pack", brief=BRIEF).id
        source = store.add(ME, campaign, secret)
        assert found()
        store.update(ME, campaign, source.id, NOTES, revision=1)
        assert not found()
        source = store.update(ME, campaign, source.id, secret, revision=2)
        assert found()
        store.remove(ME, campaign, source.id, revision=3)
        assert not found()
        store.add(ME, campaign, secret)
        assert found()
        campaigns.delete(ME, campaign, runs=())
        assert not found()


def test_a_database_with_the_migrations_before_keeps_its_campaigns(tmp_path: Path) -> None:
    path = tmp_path / "campaigns.db"
    earlier = tuple(m for m in MIGRATIONS if m.number < 11)
    with contextlib.closing(Database(path, migrations=earlier)) as old, old.write() as conn:
        conn.execute(
            "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
            "skip_steps_json, revision, created_at, updated_at) VALUES "
            "('cmp-1', 'local', 'local', 'Summer', 'ad-pack', 'planned', ?, '[]', 3, "
            "'2026-12-01T10:00:00.000000+00:00', '2026-12-02T10:00:00.000000+00:00')",
            (BRIEF.model_dump_json(),),
        )
        conn.execute(
            "INSERT INTO campaign_runs (run_id, org_id, user_id, campaign_id, brief_digest, "
            "status, settled, started_at) VALUES ('run-1', 'local', 'local', 'cmp-1', ?, "
            "'completed', 1, '2026-12-01T11:00:00.000000+00:00')",
            (BRIEF.digest(),),
        )
    with contextlib.closing(Database(path)) as new:
        campaigns, store = CampaignStore(new), SourceStore(new)
        campaign = campaigns.get(ME, "cmp-1")
        assert (campaign.name, campaign.revision, campaign.sources_digest) == ("Summer", 3, None)
        run = campaigns.latest_run(ME, "cmp-1")
        # What was generated before the change is still up to date.
        assert run is not None and run.brief_digest == campaign.settings_digest({})
        assert store.all(ME, "cmp-1") == []
        store.add(ME, "cmp-1", INTERVIEW)
        now = campaigns.get(ME, "cmp-1").settings_digest({})
        assert changed_settings(run.brief_digest, now) == ("sources",)


def test_a_backup_brings_the_sources_back(platform: Platform, tmp_path: Path) -> None:
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    file = tmp_path / "away" / "all.zip"
    create_backup(platform.settings, file, version="9.9.9")
    paths = {
        "memory_db": tmp_path / "new" / "memory.db",
        "runs_dir": tmp_path / "new" / "runs",
        "output_dir": tmp_path / "new",
    }
    settings = platform.settings.model_copy(update=paths)
    restore_backup(settings, file)
    restored = Platform(settings, background=False)
    with contextlib.closing(restored):
        assert _drafts(restored, campaign_id) == [INTERVIEW]


# --------------------------------------------------------------------------- #
# What the texts are written from
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "before, now, changed",
    [
        ("a", "a", ()),
        ("a", "b", ("brief",)),
        ("a", "a+x", ("brand",)),
        ("a+x", "a", ("brand",)),
        ("a", "a++s", ("sources",)),
        ("a+x", "a+x+s", ("sources",)),
        ("a+x+s", "a+x+t", ("sources",)),
        ("a+x+s", "a++s", ("brand",)),
        ("a++s", "b+x", ("brief", "brand", "sources")),
    ],
)
def test_each_setting_is_told_apart(before: str, now: str, changed: tuple[str, ...]) -> None:
    assert changed_settings(before, now) == changed


def test_other_sources_leave_a_text_alone_that_no_reader_is_before() -> None:
    """Every campaign type of today has a reader before each text, so only this shows it."""
    now = datetime(2026, 5, 3, tzinfo=UTC)
    campaign = Campaign(
        id="c", name="Bottle", workflow="none", sources_digest="s", created_at=now, updated_at=now
    )
    written = campaign.brief.digest()
    assert changed_settings(written, campaign.settings_digest({})) == ("sources",)
    briefs = {written: campaign.brief}
    assert outdated_by(campaign, [written], {}, Behind(sources=True), briefs) == ("sources",)
    assert outdated_by(campaign, [written], {}, Behind(sources=False), briefs) == ()
    assert outdated_by(campaign, [written], {}, None, briefs) == ("sources",)


def test_only_a_reader_and_what_follows_it_depend_on_the_sources() -> None:
    registry = AgentRegistry()
    reads = InputSpec(name="sources", kind=SOURCES_KIND, required=False)
    registry.register(make_agent("reader", inputs=(reads,)))
    registry.register(make_agent("writer", inputs=(InputSpec(name="research", kind=TEXT_KIND),)))
    registry.register(make_agent("painter"))
    definition = workflow(
        a_step("research", "reader", inputs={"sources": "input:sources"}),
        a_step("copy", "writer", inputs={"research": "step:research"}),
        a_step("visuals", "painter"),
        optional_inputs={"sources": SOURCES_KIND},
        outputs={"copy": "step:copy", "visuals": "step:visuals"},
    )
    steps = what_is_behind_steps(definition, registry)
    assert {name: behind.sources for name, behind in steps.items()} == {
        "research": True,
        "copy": True,
        "visuals": False,
    }
    texts = what_is_behind(definition, registry)
    assert {name: behind.sources for name, behind in texts.items()} == {
        "copy": True,
        "visuals": False,
    }


def test_a_source_reaches_the_steps_that_read_it_and_what_follows(platform: Platform) -> None:
    """For every campaign type: these steps run again, and no other one does."""
    for kind in platform.campaigns.types():
        campaign_id = _new(platform, workflow=kind.id)
        view = _generate(platform, campaign_id)
        assert view.run is not None and view.run.record is not None
        ran = {s.step_id for s in view.run.record.steps.values() if s.attempts}
        definition = get_template(kind.id)
        for change in (_add, _change, _remove):
            change(platform, campaign_id)
            assert _runs(platform, campaign_id) == _reached(definition, ran), kind.id
            behind = {t.item.name: t.outdated_by for t in _view(platform, campaign_id).content}
            assert set(behind.values()) == {("sources",)}, kind.id
            _generate(platform, campaign_id, fresh=False)
            assert not any(t.outdated for t in _view(platform, campaign_id).content)


def test_a_change_that_no_request_has_counts_as_well(platform: Platform) -> None:
    """Every change of a source counts, which is a rule that a person can follow. The steps for
    an article do not send the address, and no step sends the end of a long text."""
    asked = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", asked)
    campaign_id = _new(platform, workflow="seo-content-pack")
    study = SourceDraft(title="Study", text="x" * MAX_SOURCE_CHARS, url="https://example.org/a")
    platform.sources.add(ME, campaign_id, study)
    page = platform.sources.view(ME, campaign_id)
    assert page.address_limit == 0 and page.lines[0].read < MAX_SOURCE_CHARS - 1
    view = _generate(platform, campaign_id)
    assert view.run is not None and view.run.record is not None
    ran = {s.step_id for s in view.run.record.steps.values() if s.attempts}
    reached = _reached(get_template("seo-content-pack"), ran)
    end = "x" * (MAX_SOURCE_CHARS - 5) + "Qzqzq"
    changes: tuple[dict[str, str], ...] = ({"url": "https://example.org/b"}, {"text": end})
    for revision, change in enumerate(changes, 1):
        study = study.model_copy(update=change)  # one thing at a time
        source_id = page.lines[0].source.id
        platform.sources.update(ME, campaign_id, source_id, study, revision=revision)
        assert _runs(platform, campaign_id) == reached
        assert {t.outdated_by for t in _view(platform, campaign_id).content} == {("sources",)}
        _generate(platform, campaign_id, fresh=False)
    sent = "\n".join(message.content for r in asked.requests for message in r.messages)
    assert "x" * 99 in sent and "example.org" not in sent and "Qzqzq" not in sent


def _view(platform: Platform, campaign_id: str) -> CampaignView:
    return platform.campaigns.view(ME, campaign_id)


def _add(platform: Platform, campaign_id: str) -> None:
    platform.sources.add(ME, campaign_id, INTERVIEW)


def _change(platform: Platform, campaign_id: str) -> None:
    (line,) = platform.sources.view(ME, campaign_id).lines
    dated = INTERVIEW.model_copy(update={"dated": date(2026, 5, 4)})
    platform.sources.update(ME, campaign_id, line.source.id, dated, revision=1)


def _remove(platform: Platform, campaign_id: str) -> None:
    """Another one takes its place, so that this is none of the earlier states."""
    (line,) = platform.sources.view(ME, campaign_id).lines
    platform.sources.remove(ME, campaign_id, line.source.id, revision=2)
    platform.sources.add(ME, campaign_id, NOTES)


def test_a_change_of_the_channels_keeps_the_research(platform: Platform) -> None:
    """The steps that read a source hold as long as the source does."""
    campaign_id = _new(platform, workflow="full-campaign")
    platform.sources.add(ME, campaign_id, INTERVIEW)
    _generate(platform, campaign_id)
    brief = BRIEF.model_copy(update={"channels": ["linkedin", "email"]})
    revision = _revision(platform, campaign_id)
    platform.campaigns.update(ME, campaign_id, revision=revision, brief=brief)
    assert not {"audience", "market"} & _runs(platform, campaign_id)


def test_a_source_that_comes_back_brings_its_texts_back(platform: Platform) -> None:
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    platform.sources.add(ME, campaign_id, NOTES)
    before = _versions(_generate(platform, campaign_id))
    first = platform.sources.view(ME, campaign_id).lines[0].source
    platform.sources.remove(ME, campaign_id, first.id, revision=1)
    assert _runs(platform, campaign_id)
    platform.sources.add(ME, campaign_id, INTERVIEW)  # now the last one of the list
    assert platform.campaigns.plan(ME, campaign_id).up_to_date
    view = _view(platform, campaign_id)
    assert _versions(view) == before and not any(t.outdated for t in view.content)


def test_the_texts_are_right_again_after_a_source_is_removed(platform: Platform) -> None:
    """For every campaign type: generate, add a source, generate, remove it, generate.

    The demo writes the same copy with and without a source. So the last run takes some texts
    over from the run that read the source, and they are the newest version already.
    """
    for kind in platform.campaigns.types():
        campaign_id = _new(platform, workflow=kind.id)
        _generate(platform, campaign_id)
        platform.sources.add(ME, campaign_id, INTERVIEW)
        _generate(platform, campaign_id)
        (line,) = platform.sources.view(ME, campaign_id).lines
        platform.sources.remove(ME, campaign_id, line.source.id, revision=1)
        plan = platform.campaigns.plan(ME, campaign_id)
        assert (plan.expected_calls, plan.up_to_date) == (0, False), kind.id
        assert {text.change for text in plan.deliverables} == {"returns"}, kind.id
        view = _generate(platform, campaign_id, expected_calls=0)
        assert view.run is not None
        for text in view.content:
            made = (text.version.origin, text.version.run_id, text.version.brief_digest)
            assert made == (VersionOrigin.RESTORED, view.run.run.run_id, view.run.run.brief_digest)
            assert not text.outdated, (kind.id, text.item.name)
        lines, _ = platform.campaigns.page(ME, limit=20)
        assert [row.outdated for row in lines if row.campaign.id == campaign_id] == [0], kind.id
        assert platform.campaigns.plan(ME, campaign_id).up_to_date, kind.id
        with pytest.raises(ConflictError, match="nothing to write"):
            _generate(platform, campaign_id)


def test_a_text_that_was_approved_since_does_not_come_back(platform: Platform) -> None:
    """An approval says that the text is right for the campaign as it is now (ADR-049)."""
    campaign_id = _new(platform, workflow="ad-pack")
    _generate(platform, campaign_id)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    view = _generate(platform, campaign_id)
    (line,) = platform.sources.view(ME, campaign_id).lines
    platform.sources.remove(ME, campaign_id, line.source.id, revision=1)
    ads = next(text for text in view.content if text.item.name == "ads")
    assert not platform.launch.approve(ME, campaign_id, ads.item.id, version=2).outdated
    plan = platform.campaigns.plan(ME, campaign_id)
    assert {text.name: text.change for text in plan.deliverables} == {
        "ads": "kept",
        "copy": "returns",
    }
    view = _generate(platform, campaign_id, expected_calls=0)
    assert _versions(view) == {"ads": 2, "copy": 3}
    assert not any(text.outdated for text in view.content)


def test_a_text_that_a_run_brings_back_is_right_for_what_that_run_was_started_with(
    platform: Platform,
) -> None:
    """An older version comes back from a run that read a source which is gone since."""
    campaign_id = _new(platform, workflow="full-campaign")
    _generate(platform, campaign_id)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    # A run with the source, then one in another tone, then the first tone without the source.
    for brief in (BRIEF.model_copy(update={"tone": "calm"}), BRIEF):
        _generate(platform, campaign_id)
        revision = _revision(platform, campaign_id)
        platform.campaigns.update(ME, campaign_id, revision=revision, brief=brief)
    (line,) = platform.sources.view(ME, campaign_id).lines
    platform.sources.remove(ME, campaign_id, line.source.id, revision=1)
    view = _generate(platform, campaign_id, expected_calls=0)
    ads = next(text for text in view.content if text.item.name == "ads")
    # The ads of the run with the source: the copy that they were made from says the same.
    assert (ads.version.number, ads.version.restored_from) == (4, 2)
    assert not any(text.outdated for text in view.content)
    assert platform.campaigns.plan(ME, campaign_id).up_to_date


def test_a_plan_from_before_a_source_is_not_started(platform: Platform) -> None:
    campaign_id = _new(platform)
    read = _revision(platform, campaign_id)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    with pytest.raises(ConflictError):
        platform.campaigns.generate(ME, campaign_id, revision=read)
    assert platform.campaigns.view(ME, campaign_id).run is None


def test_a_finding_shows_which_source_it_is_from(platform: Platform) -> None:
    campaign_id = _new(platform)
    platform.sources.add(ME, campaign_id, INTERVIEW)
    _generate(platform, campaign_id)
    strategy = platform.strategy.read(ME, campaign_id)
    audience = strategy.parts[0].findings
    (source,) = audience.sources
    assert source.title == "Interview with a customer (2026-05-03)"
    assert (source.source, source.excerpt) == (INTERVIEW.url, INTERVIEW.text)
    (cited,) = (claim for claim in audience.claims if claim.evidence_ids)
    assert (cited.basis, cited.evidence_ids) == (Basis.USER_PROVIDED, (source.id,))
    assert cited.statement.endswith(
        'begins: "I carry two bottles, because the old one leaks in my bag."'
    )
    assert strategy.source is not None and strategy.source.simulated
    assert strategy.source.outdated_by == ()
    platform.sources.add(ME, campaign_id, NOTES)
    after = platform.strategy.read(ME, campaign_id).source
    assert after is not None and after.outdated_by == ("sources",)


def test_strategy_shows_of_a_source_what_the_step_read(platform: Platform) -> None:
    """A reader checks a finding against the words that the model had, and no more. Where a
    source is cut, the page Strategy names the number that the page of the sources gives."""
    campaign_id = _new(platform)
    for number in range(MAX_SOURCES):
        text = f"Line {number} of the interview. " + f"word{number} " * 3300
        platform.sources.add(ME, campaign_id, SourceDraft(title=f"Interview {number}", text=text))
    page = {line.source.title: line for line in platform.sources.view(ME, campaign_id).lines}
    _generate(platform, campaign_id)
    shown = [
        source
        for part in platform.strategy.read(ME, campaign_id).parts
        for source in part.findings.sources
    ]
    assert shown
    for source in shown:
        line = page[source.title]
        assert 0 < line.read < len(line.source.text)
        size = f"the first {line.read:,} of {len(line.source.text):,} characters"
        assert source.excerpt == f"{line.source.text[: line.read]}\n[cut here: {size}]"


# --------------------------------------------------------------------------- #
# How much is read
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "sizes, limit, read",
    [
        ([], 100, []),
        ([10, 20], 100, [10, 20]),
        ([500, 20], 100, [80, 20]),
        ([500, 600, 10], 100, [45, 45, 10]),
        ([500, 500], 0, [0, 0]),
    ],
)
def test_short_texts_are_read_whole_and_long_ones_share(
    sizes: list[int], limit: int, read: list[int]
) -> None:
    assert shares(sizes, limit) == read


def test_what_is_sent_of_a_title_and_an_address_takes_its_room_from_the_texts() -> None:
    address = "https://example.org/" + "a" * 300
    study = SourceDocument(name="Study", content="x" * 900, origin=address, dated=date(2026, 5, 3))
    notes = SourceDocument(name="Notes", content="y" * 900)
    plain, placed = (readings([study, notes], Room(limit=600, origin=o)) for o in (False, True))
    assert [(part.name, part.address) for part in plain] == [
        ("Study (2026-05-03)", 0),
        ("Notes", 0),
    ]
    # Of a long address a request has the start, and a mark that it goes on.
    start = address[:MAX_ORIGIN_CHARS]
    assert [(part.name, part.address) for part in placed] == [
        (f"Study (2026-05-03) - {start}...", MAX_ORIGIN_CHARS),
        ("Notes - user:Notes", 0),
    ]
    for parts in (plain, placed):
        named, texts = (sum(len(part.name) for part in parts), [len(p.text) for p in parts])
        assert named + sum(texts) == 600 and max(texts) - min(texts) <= 1
    assert len(plain[0].text) > len(placed[0].text) > 0
    # Lines that fill the room alone are sent all the same, and nothing of the texts.
    assert [part.text for part in readings([study, notes], Room(limit=10))] == ["", ""]


def test_the_room_of_a_request_is_counted_in_bytes() -> None:
    """A character of Japanese has three, so a third as many fit, and no half of one."""
    kana, plain = "\u3042" * 300, "b" * 300
    documents = [SourceDocument(name="A", content=kana), SourceDocument(name="B", content=plain)]
    read = readings(documents, Room(limit=202))
    assert [part.text for part in read] == [kana[:33], plain[:100]]
    # A text is short or long by its bytes: here the one in English is read whole.
    assert [part.text for part in readings(documents, Room(limit=1002))] == [kana[:233], plain]
    whole = readings(documents, Room(limit=2 + 900 + 300))
    assert [part.text for part in whole] == [kana, plain]


def test_the_steps_of_a_campaign_type_that_read_sources_share_alike(platform: Platform) -> None:
    """The page has one number for each source, which is right for every step that reads it."""
    registry = platform.engine.registry
    for kind in platform.campaigns.types():
        rooms = {
            item.room
            for step in get_template(kind.id).steps
            for item in registry.spec(step.agent).inputs
            if step.inputs.get(item.name) == "input:sources"
        }
        assert len(rooms) == 1 and None not in rooms, kind.id


def test_no_step_that_reads_sources_can_be_left_out(platform: Platform) -> None:
    """A campaign can leave out optional steps. The page names the steps that read a source and
    how much they read, which is right for every campaign only if none of them is optional."""
    for kind in platform.campaigns.types():
        readers = [
            step for step in get_template(kind.id).steps if "input:sources" in step.inputs.values()
        ]
        assert readers and not any(step.optional for step in readers), kind.id


def test_what_the_page_says_is_what_every_step_reads(platform: Platform) -> None:
    """The number of characters on the page, and the text in the requests, for every type."""
    long = [
        SourceDraft(title=f"S{n}", text=f"{n}" * size) for n, size in enumerate((900, 9000, 7000))
    ]
    for kind in platform.campaigns.types():
        campaign_id = _new(platform, workflow=kind.id)
        for draft in long:
            platform.sources.add(ME, campaign_id, draft)
        view = platform.sources.view(ME, campaign_id)
        assert view.readers and sum(line.read for line in view.lines) <= view.limit
        record = _generate(platform, campaign_id).run
        assert record is not None and record.record is not None
        steps = [s for s in record.record.definition.steps if "input:sources" in s.inputs.values()]
        assert len(steps) == len(view.readers)
        for step in steps:
            notes = record.record.steps[step.id].notes
            for line in view.lines[1:]:
                size = f"first {line.read:,} of {len(line.source.text):,} characters"
                assert f"read the {size} of the source '{line.source.title}'" in notes, step.id
            assert not any("'S0'" in note for note in notes)
        bundle = record.record.inputs["sources"].as_model(SourceBundle)
        assert [len(d.content) for d in bundle.documents] == [900, 9000, 7000]


@pytest.mark.parametrize(
    "kind, name", [("full-campaign", "T0 - user:T0"), ("seo-content-pack", "T0")]
)
def test_sources_of_one_length_get_on_the_page_what_a_request_has(
    platform: Platform, kind: str, name: str
) -> None:
    """One of them gets the characters that are left over. Which one follows from the order of
    a run, and not from the order in which they were added. ``name`` is the line that a step
    of this type names a source with: it takes its room from the texts."""
    asked = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", asked)
    campaign_id = _new(platform, workflow=kind)
    for digit in "6543210":
        platform.sources.add(ME, campaign_id, SourceDraft(title=f"T{digit}", text=digit * 1000))
    view = platform.sources.view(ME, campaign_id)
    page = {line.source.text[0]: line.read for line in view.lines}
    assert sum(page.values()) + len(page) * len(name) == view.limit
    assert len(set(page.values())) == 2
    run = _generate(platform, campaign_id).run
    assert run is not None and run.record is not None
    readers = [s for s in run.record.definition.steps if "input:sources" in s.inputs.values()]
    for step in readers:
        notes = run.record.steps[step.id].notes
        for digit, read in page.items():
            assert f"read the first {read:,} of 1,000 characters of the source 'T{digit}'" in notes
    sent = [
        {
            run[0]: len(run)
            for run in re.findall(r"0{99,}|1{99,}|2{99,}|3{99,}|4{99,}|5{99,}|6{99,}", text)
        }
        for request in asked.requests
        if request.metadata["agent"] in {step.agent for step in readers}
        for text in [request.messages[-1].content]
    ]
    with_sources = [found for found in sent if found]
    assert len(with_sources) >= len(readers)
    assert all(found == page for found in with_sources)


def _tokens(request: CompletionRequest) -> int:
    """The size of a request as a provider estimates it, with the answer."""
    return sum(len(m.content.encode()) for m in request.messages) // 3 + (request.max_tokens or 0)


def _longest_runs(text: str, marks: str) -> dict[str, int]:
    """How often each of the characters stands in a row, at the most."""
    return {
        mark: max((len(run) for run in re.findall(f"{mark}+", text)), default=0) for mark in marks
    }


@pytest.mark.parametrize(
    "marks, title, address",
    [
        ("0123456789", "t" * (MAX_TITLE_CHARS - 2), "https://example.org/" + "u" * 1979),
        ("".join(chr(0x3042 + 2 * n) for n in range(MAX_SOURCES)), "Source", ""),
    ],
    ids=["long titles and addresses", "japanese"],
)
def test_ten_sources_at_their_limits_fit_into_a_request_of_the_free_tier(
    platform: Platform, marks: str, title: str, address: str
) -> None:
    """The estimate of a provider counts bytes, and a title and an address are sent as well.
    The page still says what every request has of each text."""
    asked = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", asked)
    campaign_id = _new(platform, workflow="full-campaign")
    for number, mark in enumerate(marks):
        draft = SourceDraft(
            title=f"{number} {title}",
            url=address and f"{address}{number}",
            text=mark * MAX_SOURCE_CHARS,
        )
        platform.sources.add(ME, campaign_id, draft)
    view = platform.sources.view(ME, campaign_id)
    page = {line.source.text[0]: line.read for line in view.lines}
    assert all(0 < read < MAX_SOURCE_CHARS for read in page.values())
    _generate(platform, campaign_id)
    cap = BUILTIN_PROFILES["groq"].request_cap_for("openai/gpt-oss-120b")
    assert cap == 8000
    read = [r for r in asked.requests if r.metadata["agent"].endswith("_research")]
    assert {r.metadata["agent"] for r in read} == {"audience_research", "market_research"}
    assert max(map(_tokens, read)) < cap
    with_sources = [r for r in read if marks[0] * 9 in r.messages[-1].content]
    assert len(with_sources) == 2
    for request in with_sources:
        assert _longest_runs(request.messages[-1].content, marks) == page


def test_titles_that_fill_the_room_alone_leave_none_for_the_texts(platform: Platform) -> None:
    """A title is sent whole. Ten of 200 characters with four bytes each are more than the room
    of a request: the page says that nothing of the texts is read, the steps note it, and the
    request is still one that the free tier takes."""
    asked = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", asked)
    campaign_id = _new(platform, workflow="full-campaign")
    rose, kana = "\U0001f339", "\u3042"
    titles = [f"{number}{rose * (MAX_TITLE_CHARS - 1)}" for number in range(MAX_SOURCES)]
    for title in titles:
        draft = SourceDraft(title=title, text=kana * MAX_SOURCE_CHARS, dated=date(2026, 5, 3))
        platform.sources.add(ME, campaign_id, draft)
    view = platform.sources.view(ME, campaign_id)
    assert [line.read for line in view.lines] == [0] * MAX_SOURCES
    run = _generate(platform, campaign_id).run
    assert run is not None and run.record is not None
    readers = [s for s in run.record.definition.steps if "input:sources" in s.inputs.values()]
    for step in readers:
        notes = run.record.steps[step.id].notes
        for title in titles:
            assert f"read the first 0 of 20,000 characters of the source {title!r}" in notes
    read = [r for r in asked.requests if r.metadata["agent"].endswith("_research")]
    with_sources = [r for r in read if titles[0] in r.messages[-1].content]
    assert len(with_sources) == 2
    for request in with_sources:
        text = request.messages[-1].content
        assert all(f"{title} (2026-05-03) - user:" in text for title in titles)
        assert kana not in text and text.count("[cut here: the first 0 of 20,000 characters]") == 10
    assert max(map(_tokens, read)) < BUILTIN_PROFILES["groq"].request_cap_for("openai/gpt-oss-120b")


@pytest.mark.parametrize(
    "kind, read", [("full-campaign", MAX_ORIGIN_CHARS), ("seo-content-pack", 0)]
)
def test_a_long_address_is_not_cut_in_silence(platform: Platform, kind: str, read: int) -> None:
    """The research names where a source is from, with the start of a long address. The page
    says how much that is, and the step notes it. The steps for an article do not send it."""
    asked = FakeProvider(offline_responder)
    platform.engine.router.add_provider("fake", asked)
    address = "https://example.org/" + "u" * 400
    campaign_id = _new(platform, workflow=kind)
    platform.sources.add(ME, campaign_id, SourceDraft(title="Page", text="Cold.", url=address))
    view = platform.sources.view(ME, campaign_id)
    assert (view.address_limit, view.lines[0].read) == (read, len("Cold."))
    run = _generate(platform, campaign_id).run
    assert run is not None and run.record is not None
    readers = [s for s in run.record.definition.steps if "input:sources" in s.inputs.values()]
    note = f"read the first {read} of {len(address)} characters of the address of the source 'Page'"
    assert [note in run.record.steps[step.id].notes for step in readers] == [read > 0] * 2
    sent = [
        request.messages[-1].content
        for request in asked.requests
        if request.metadata["agent"] in {step.agent for step in readers}
        and "Cold." in request.messages[-1].content
    ]
    assert len(sent) >= 2 and not any(address in text for text in sent)
    assert [f"Page - {address[:read]}...\nCold." in text for text in sent] == [read > 0] * len(sent)
    assert ["u" * 9 in text for text in sent] == [read > 0] * len(sent)


def test_no_word_of_a_source_is_in_the_log_of_the_program(
    platform: Platform, caplog: pytest.LogCaptureFixture
) -> None:
    campaign_id = _new(platform, workflow="full-campaign")
    with caplog.at_level(logging.DEBUG):
        platform.sources.add(ME, campaign_id, INTERVIEW)
        source = platform.sources.view(ME, campaign_id).lines[0].source
        _generate(platform, campaign_id)
        platform.sources.update(ME, campaign_id, source.id, NOTES, revision=1)
        with pytest.raises(ConflictError):
            platform.sources.remove(ME, campaign_id, source.id, revision=1)
        platform.sources.remove(ME, campaign_id, source.id, revision=2)
    for word in ("two bottles", "customer", "Survey", "coffee on the way"):
        assert word not in caplog.text
