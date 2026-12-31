"""Fact sheets, approvals and the activity log in the campaign database (ADR-048, ADR-049)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import pytest

from campaign_forge.domain import Artifact, ProducedBy, Scope
from campaign_forge.domain.activity import Activity, ActivityEntry, ActivityKind
from campaign_forge.domain.campaign import (
    BriefDraft,
    Campaign,
    CampaignDates,
    CampaignStatus,
    ContentItem,
    VersionOrigin,
)
from campaign_forge.domain.facts import Fact, FactDraft, FactKind
from campaign_forge.exceptions import (
    CapacityError,
    ConflictError,
    NotFoundError,
    StorageError,
)
from campaign_forge.storage import (
    MIGRATIONS,
    ActivityStore,
    CampaignStore,
    Database,
    FactStore,
    Output,
    ReviewStore,
)
from campaign_forge.storage import activity as activity_module
from campaign_forge.storage import facts as facts_module
from campaign_forge.storage import reviews as reviews_module

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
BRIEF = BriefDraft(product_name="EcoSip", channels=["email"])
PRICE = FactDraft(label="Price", kind=FactKind.PRICE, value="29 EUR", source="Price list")


@pytest.fixture
def database() -> Iterator[Database]:
    with contextlib.closing(Database()) as opened:
        yield opened


@pytest.fixture
def campaigns(database: Database) -> CampaignStore:
    return CampaignStore(database)


@pytest.fixture
def facts(database: Database) -> FactStore:
    return FactStore(database)


@pytest.fixture
def reviews(database: Database) -> ReviewStore:
    return ReviewStore(database)


@pytest.fixture
def activity(database: Database) -> ActivityStore:
    return ActivityStore(database)


def _campaign(store: CampaignStore, scope: Scope = ME) -> Campaign:
    return store.create(scope, name="Summer", workflow="email-sequence", brief=BRIEF)


def _text(body: str) -> Artifact:
    return Artifact(
        kind="content.email_sequence@1",
        data={"body": body},
        produced_by=ProducedBy(agent_id="email_marketing"),
    )


def _generated(store: CampaignStore, campaign: Campaign, run_id: str = "run-1") -> ContentItem:
    run = store.link_run(ME, campaign.id, run_id, revision=campaign.revision, status="starting")
    store.adopt(ME, run, [Output("email", _text("one"))], status="completed", settled=True)
    return store.items(ME, campaign.id)[0][0]


def _update(store: CampaignStore, campaign: Campaign, **changes: Any) -> Campaign:
    values: dict[str, Any] = {
        "name": campaign.name,
        "workflow": campaign.workflow,
        "brief": campaign.brief,
        "skip_steps": campaign.skip_steps,
    }
    return store.update(ME, campaign.id, revision=campaign.revision, **{**values, **changes})


def _log(activity: ActivityStore, campaign: Campaign) -> list[Activity]:
    """Every entry, oldest first."""
    entries, more = activity.page(ME, campaign.id, limit=100)
    assert more is None
    return entries[::-1]


# --------------------------------------------------------------------------- #
# Migration
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("numbers", [(1,), (1, 3)])
def test_an_older_database_is_upgraded_with_its_campaigns(
    tmp_path: Path, numbers: tuple[int, ...]
) -> None:
    """Number 3 comes from another branch, so a file can have it without number 2."""
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(m for m in MIGRATIONS if m.number in numbers)
    moment = datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat()
    text = _text("one").model_dump_json()
    with contextlib.closing(Database(path, migrations=earlier)) as old, old.write() as conn:
        mine = (ME.org_id, ME.user_id)
        conn.execute(
            "INSERT INTO campaigns VALUES ('cmp-1', ?, ?, 'Summer', 'email-sequence', 'planned', "
            "?, '[]', 3, ?, ?)",
            (*mine, BRIEF.model_dump_json(), moment, moment),
        )
        conn.execute(
            "INSERT INTO content_items VALUES ('itm-1', ?, ?, 'cmp-1', 'email', "
            "'content.email_sequence@1', ?)",
            (*mine, moment),
        )
        conn.execute(
            "INSERT INTO content_versions VALUES ('itm-1', 1, ?, ?, ?, 'generated', ?, NULL, "
            "NULL, 0, NULL, '', ?)",
            (*mine, text, BRIEF.digest(), moment),
        )
        if 3 in numbers:
            conn.execute(
                "INSERT INTO campaign_runs VALUES "
                "('run-1', ?, ?, 'cmp-1', ?, 'completed', 1, ?, ?)",
                (*mine, BRIEF.digest(), moment, BRIEF.model_dump_json()),
            )
            conn.execute(
                "INSERT INTO custom_workflows VALUES (?, ?, 'mine', '{}', ?)", (*mine, moment)
            )
    with contextlib.closing(Database(path)) as database:
        with database.read() as conn:
            applied = conn.execute("SELECT number FROM storage_migrations").fetchall()
            workflows = conn.execute("SELECT id FROM custom_workflows").fetchall()
        assert sorted(n for (n,) in applied) == [m.number for m in MIGRATIONS]
        assert [w for (w,) in workflows] == (["mine"] if 3 in numbers else [])
        campaigns, facts = CampaignStore(database), FactStore(database)
        campaign = campaigns.get(ME, "cmp-1")
        assert campaigns.briefs(ME, "cmp-1") == ({BRIEF.digest(): BRIEF} if 3 in numbers else {})
        assert (campaign.status, campaign.revision) == (CampaignStatus.PLANNED, 3)
        assert campaign.dates == CampaignDates()
        ((item, version),) = campaigns.items(ME, "cmp-1")
        assert version.artifact.data == {"body": "one"}
        # What happened before the log existed is not invented.
        assert ActivityStore(database).page(ME, "cmp-1", limit=10) == ([], None)
        ReviewStore(database).approve(
            ME, "cmp-1", item.id, version=1, brief=BRIEF, settings=BRIEF.digest()
        )
        fact = facts.add(ME, "cmp-1", PRICE)
    with contextlib.closing(Database(path)) as again:
        assert FactStore(again).all(ME, "cmp-1") == [fact]
        assert len(ReviewStore(again).approvals(ME, "cmp-1")) == 1
    (backup,) = tmp_path.glob("*.bak")
    assert backup.name.startswith(f"campaign_forge.db.v{numbers[-1]}-")
    with contextlib.closing(sqlite3.connect(backup)) as copy:
        assert copy.execute("SELECT name FROM campaigns").fetchall() == [("Summer",)]


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #
def test_dates_are_kept_until_they_are_changed(
    campaigns: CampaignStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    dates = CampaignDates(start=date(2027, 3, 1), end=date(2027, 3, 14))
    dated = _update(campaigns, campaign, dates=dates)
    assert dated.dates == dates
    renamed = _update(campaigns, dated, name="Spring")
    assert (renamed.dates, renamed.revision) == (dates, 3)
    assert _update(campaigns, renamed, dates=dates).revision == 3
    assert _update(campaigns, renamed, dates=CampaignDates()).dates.start is None
    assert [e.fields for e in _log(activity, campaign)[1:]] == [("dates",), ("name",)]


# --------------------------------------------------------------------------- #
# Facts
# --------------------------------------------------------------------------- #
def test_a_changed_fact_keeps_its_older_values(
    campaigns: CampaignStore, facts: FactStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    fact = facts.add(ME, campaign.id, PRICE)
    assert (fact.value, fact.source, fact.former, fact.revision) == (
        "29 EUR",
        "Price list",
        (),
        1,
    )

    def change(old: Fact, **changes: Any) -> Fact:
        return facts.update(
            ME, campaign.id, fact.id, PRICE.model_copy(update=changes), revision=old.revision
        )

    second = change(fact, value="35 EUR")
    third = change(second, value="39 EUR")
    assert third.former == ("35 EUR", "29 EUR")
    back = change(third, value="29 EUR")
    assert back.former == ("39 EUR", "35 EUR")
    assert change(back, value="29 EUR") == back  # nothing changed, so nothing is written
    percentage = change(back, kind=FactKind.PERCENTAGE, value="20%")
    assert percentage.former == ()
    assert facts.all(ME, campaign.id) == [percentage]
    told = [(e.kind.value, e.fact, e.before, e.after) for e in _log(activity, campaign)[1:4]]
    assert told == [
        ("fact_added", "Price", None, "29 EUR"),
        ("fact_changed", "Price", "29 EUR", "35 EUR"),
        ("fact_changed", "Price", "35 EUR", "39 EUR"),
    ]
    facts.remove(ME, campaign.id, fact.id, revision=percentage.revision)
    assert facts.all(ME, campaign.id) == []
    assert _log(activity, campaign)[-1].kind is ActivityKind.FACT_REMOVED


def test_a_fact_can_take_over_a_value_that_was_in_use_before(
    campaigns: CampaignStore, facts: FactStore
) -> None:
    campaign = _campaign(campaigns)
    draft = PRICE.model_copy(update={"value": "35 EUR"})
    assert facts.add(ME, campaign.id, draft, replaces="29 EUR").former == ("29 EUR",)
    assert facts.add(ME, campaign.id, draft, replaces="35 EUR").former == ()


def test_only_the_last_older_values_are_kept(
    campaigns: CampaignStore, facts: FactStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(facts_module, "MAX_FORMER_VALUES", 2)
    campaign = _campaign(campaigns)
    fact = facts.add(ME, campaign.id, PRICE)
    for number in range(1, 5):
        draft = PRICE.model_copy(update={"value": f"{number} EUR"})
        fact = facts.update(ME, campaign.id, fact.id, draft, revision=fact.revision)
    assert fact.former == ("3 EUR", "2 EUR")


def test_a_fact_that_changed_meanwhile_is_not_overwritten(
    campaigns: CampaignStore, facts: FactStore
) -> None:
    campaign = _campaign(campaigns)
    fact = facts.add(ME, campaign.id, PRICE)
    newer = PRICE.model_copy(update={"value": "35 EUR"})
    facts.update(ME, campaign.id, fact.id, newer, revision=1)
    with pytest.raises(ConflictError, match="'Price' was changed.*was not saved"):
        facts.update(ME, campaign.id, fact.id, PRICE, revision=1)
    with pytest.raises(ConflictError):
        facts.remove(ME, campaign.id, fact.id, revision=1)
    assert facts.get(ME, campaign.id, fact.id).value == "35 EUR"


def test_a_fact_sheet_has_a_limit_and_keeps_no_secret(
    campaigns: CampaignStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(facts_module, "MAX_FACTS_PER_CAMPAIGN", 1)
    with contextlib.closing(Database(secrets=["very-secret-value"])) as database:
        facts = FactStore(database)
        campaign = _campaign(CampaignStore(database))
        fact = facts.add(
            ME, campaign.id, PRICE.model_copy(update={"source": "key very-secret-value"})
        )
        assert "very-secret-value" not in fact.source
        with pytest.raises(CapacityError, match="already has 1 facts"):
            facts.add(ME, campaign.id, PRICE)


# --------------------------------------------------------------------------- #
# Approvals and accepted notes
# --------------------------------------------------------------------------- #
def test_an_approval_belongs_to_one_version(
    campaigns: CampaignStore, reviews: ReviewStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    for _ in range(2):  # the second time changes nothing
        reviews.approve(ME, campaign.id, item.id, version=1, brief=BRIEF, settings=BRIEF.digest())
    assert list(reviews.approvals(ME, campaign.id)) == [(item.id, 1)]
    source = campaigns.version(ME, item)
    campaigns.add_version(
        ME, item, _text("two"), base=1, origin=VersionOrigin.EDITED, source=source
    )
    assert (item.id, 2) not in reviews.approvals(ME, campaign.id)
    with pytest.raises(ConflictError, match="Read it before you approve it"):
        reviews.approve(ME, campaign.id, item.id, version=1, brief=BRIEF, settings=BRIEF.digest())
    reviews.approve(ME, campaign.id, item.id, version=2, brief=BRIEF, settings=BRIEF.digest())
    for _ in range(2):
        reviews.withdraw(ME, campaign.id, item.id, version=2)
    assert list(reviews.approvals(ME, campaign.id)) == [(item.id, 1)]
    told = [(e.kind.value, e.version) for e in _log(activity, campaign)[3:]]
    assert told == [
        ("text_approved", 1),
        ("text_edited", 2),
        ("text_approved", 2),
        ("approval_withdrawn", 2),
    ]


def test_the_table_knows_the_brief_that_a_text_was_approved_for(
    campaigns: CampaignStore, reviews: ReviewStore
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    dry = BRIEF.model_copy(update={"tone": "Dry"})
    _update(campaigns, campaign, brief=dry)
    first, second = BRIEF.digest(), dry.digest()
    assert campaigns.page(ME, limit=1).rows[0].items == (("email", (first,)),)
    reviews.approve(ME, campaign.id, item.id, version=1, brief=dry, settings=dry.digest())
    (row,) = campaigns.page(ME, limit=1).rows
    assert row.items == (("email", (first, second)),)
    # No run has this brief. It is kept with the approval, to see later what has changed.
    assert row.briefs == campaigns.briefs(ME, campaign.id) == {first: BRIEF, second: dry}
    assert campaigns.briefs(OTHER, campaign.id) == {}
    source = campaigns.version(ME, item)
    campaigns.add_version(
        ME, item, _text("two"), base=1, origin=VersionOrigin.EDITED, source=source
    )
    assert campaigns.page(ME, limit=1).rows[0].items == (("email", (first,)),)


def test_a_text_that_a_run_brings_back_is_not_logged_as_a_persons_work(
    campaigns: CampaignStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    source = campaigns.version(ME, item)
    who: tuple[tuple[str | None, Literal["person", "program"]], ...]
    who = ((None, "person"), ("run-2", "program"))
    for run_id, by in who:
        campaigns.add_version(
            ME,
            item,
            source.artifact,
            base=campaigns.version(ME, item).number,
            origin=VersionOrigin.RESTORED,
            source=source,
            run_id=run_id,
            by=by,
        )
    told = [(e.kind.value, e.by, e.run_id, e.version) for e in _log(activity, campaign)[-2:]]
    assert told == [
        ("text_restored", "person", None, 2),
        ("text_restored", "program", "run-2", 3),
    ]


def test_a_note_is_accepted_once_and_can_be_taken_back(
    campaigns: CampaignStore, reviews: ReviewStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    for _ in range(2):
        reviews.accept(ME, campaign.id, item.id, key="price:29:EUR", quote="29 EUR")
        reviews.accept(ME, campaign.id, None, key="field:{first_name}", quote="{first_name}")
    here, everywhere = reviews.accepted(ME, campaign.id)
    assert (here.item_id, here.key, here.quote) == (item.id, "price:29:EUR", "29 EUR")
    assert everywhere.item_id is None
    reviews.undo(ME, campaign.id, here.id)
    assert reviews.accepted(ME, campaign.id) == [everywhere]
    with pytest.raises(NotFoundError):
        reviews.undo(ME, campaign.id, here.id)
    monkeypatch.setattr(reviews_module, "MAX_ACCEPTED_PER_CAMPAIGN", 1)
    with pytest.raises(CapacityError):
        reviews.accept(ME, campaign.id, item.id, key="price:1:EUR", quote="1 EUR")


# --------------------------------------------------------------------------- #
# The log
# --------------------------------------------------------------------------- #
def test_the_log_tells_what_happened_and_by_whom(
    campaigns: CampaignStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    source = campaigns.version(ME, item)
    for origin, note in ((VersionOrigin.RESTORED, ""), (VersionOrigin.CORRECTED, "Price")):
        base = campaigns.version(ME, item).number
        campaigns.add_version(
            ME, item, _text(note), base=base, origin=origin, source=source, note=note
        )
    campaigns.set_status(ME, campaign.id, CampaignStatus.PLANNED)
    reason = ActivityEntry(kind=ActivityKind.STATUS_CHANGED, note="The shop opens", open_points=2)
    campaigns.set_status(ME, campaign.id, CampaignStatus.ACTIVE, revision=1, entry=reason)
    assert campaigns.get(ME, campaign.id).revision == 2
    log = _log(activity, campaign)
    assert [(e.kind.value, e.by) for e in log] == [
        ("created", "person"),
        ("run_started", "person"),
        ("run_stopped", "program"),
        ("text_restored", "person"),
        ("text_corrected", "person"),
        ("status_changed", "program"),
        ("status_changed", "person"),
    ]
    assert (log[2].run_id, log[2].status) == ("run-1", "completed")
    assert (log[4].item_id, log[4].version, log[4].note) == (item.id, 3, "Price")
    assert (log[6].status, log[6].note, log[6].open_points) == ("active", "The shop opens", 2)
    assert activity.last(ME, campaign.id, ActivityKind.STATUS_CHANGED) == log[6]
    assert activity.last(ME, campaign.id, ActivityKind.FACT_ADDED) is None


def test_a_status_needs_the_current_revision(
    campaigns: CampaignStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    _update(campaigns, campaign, name="Spring")
    with pytest.raises(ConflictError):
        campaigns.set_status(ME, campaign.id, CampaignStatus.ACTIVE, revision=1)
    assert campaigns.get(ME, campaign.id).status is CampaignStatus.DRAFT
    assert len(_log(activity, campaign)) == 2


def test_the_end_of_a_run_is_told_once(campaigns: CampaignStore, activity: ActivityStore) -> None:
    campaign = _campaign(campaigns)
    run = campaigns.link_run(ME, campaign.id, "run-1", revision=1, status="starting")
    for status, settled in (("running", False), ("paused", False), ("completed", True)):
        for body in ("a", "b"):  # two readers take over different outputs
            campaigns.adopt(ME, run, [Output(body, _text(body))], status=status, settled=settled)
    stopped = [e.status for e in _log(activity, campaign) if e.kind is ActivityKind.RUN_STOPPED]
    assert stopped == ["paused", "completed"]


def test_a_run_that_could_not_start_leaves_no_entry(
    campaigns: CampaignStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    campaigns.link_run(ME, campaign.id, "run-1", revision=1, status="starting")
    campaigns.unlink_run(ME, "run-1")
    assert [e.kind for e in _log(activity, campaign)] == [ActivityKind.CREATED]


def test_saving_while_typing_is_one_change_of_the_brief(
    campaigns: CampaignStore, activity: ActivityStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = _campaign(campaigns)

    def brief(**changes: Any) -> None:
        nonlocal campaign
        campaign = _update(campaigns, campaign, brief=campaign.brief.model_copy(update=changes))

    brief(goal="Se")
    brief(goal="Sell")
    brief(goal="Sell more", tone="Dry")
    brief(tone="Warm")
    changes = [e.fields for e in _log(activity, campaign)[1:]]
    assert changes == [("goal",), ("tone",)]
    later = (datetime.now(timezone.utc) + timedelta(minutes=11)).isoformat()
    monkeypatch.setattr(activity_module, "now", lambda: later)
    brief(goal="Sell bottles")
    assert _log(activity, campaign)[-1].fields == ("goal",)


def test_the_log_is_read_in_pages(campaigns: CampaignStore, activity: ActivityStore) -> None:
    campaign = _campaign(campaigns)
    for number in range(4):
        campaigns.link_run(ME, campaign.id, f"run-{number}", revision=1, status="completed")
        run = campaigns.latest_run(ME, campaign.id)
        assert run is not None
        campaigns.adopt(ME, run, (), status="completed", settled=True)
    first, before = activity.page(ME, campaign.id, limit=3)
    second, end = activity.page(ME, campaign.id, limit=3, before=before)
    assert [e.run_id for e in first + second] == ["run-3", "run-2", "run-1", "run-0", None]
    assert end is None


def test_the_database_itself_refuses_to_change_the_log(
    database: Database, campaigns: CampaignStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    with pytest.raises(StorageError, match="cannot be changed"), database.write() as conn:
        conn.execute("UPDATE activity SET kind = 'fact_added'")
    assert _log(activity, campaign)[0].kind is ActivityKind.CREATED


# --------------------------------------------------------------------------- #
# Tenants
# --------------------------------------------------------------------------- #
def test_another_tenant_reaches_none_of_it(
    campaigns: CampaignStore, facts: FactStore, reviews: ReviewStore, activity: ActivityStore
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    fact = facts.add(ME, campaign.id, PRICE)
    reviews.approve(ME, campaign.id, item.id, version=1, brief=BRIEF, settings=BRIEF.digest())
    reviews.accept(ME, campaign.id, item.id, key="k", quote="q")
    (accepted,) = reviews.accepted(ME, campaign.id)
    before = _log(activity, campaign)
    calls: list[Callable[[], object]] = [
        lambda: facts.all(OTHER, campaign.id),
        lambda: facts.get(OTHER, campaign.id, fact.id),
        lambda: facts.add(OTHER, campaign.id, PRICE),
        lambda: facts.update(OTHER, campaign.id, fact.id, PRICE, revision=1),
        lambda: facts.remove(OTHER, campaign.id, fact.id, revision=1),
        lambda: reviews.approvals(OTHER, campaign.id),
        lambda: reviews.approve(
            OTHER, campaign.id, item.id, version=1, brief=BRIEF, settings=BRIEF.digest()
        ),
        lambda: reviews.withdraw(OTHER, campaign.id, item.id, version=1),
        lambda: reviews.accepted(OTHER, campaign.id),
        lambda: reviews.accept(OTHER, campaign.id, item.id, key="z", quote="z"),
        lambda: reviews.accept(OTHER, campaign.id, None, key="z", quote="z"),
        lambda: reviews.undo(OTHER, campaign.id, accepted.id),
        lambda: activity.page(OTHER, campaign.id, limit=10),
        lambda: activity.last(OTHER, campaign.id, ActivityKind.CREATED),
    ]
    for call in calls:
        with pytest.raises(NotFoundError):
            call()
    campaigns.unlink_run(OTHER, "run-1")
    campaigns.delete_scope(OTHER)
    assert facts.all(ME, campaign.id) == [fact]
    assert len(reviews.approvals(ME, campaign.id)) == 1
    assert reviews.accepted(ME, campaign.id) == [accepted]
    assert _log(activity, campaign) == before


def test_a_fact_is_only_found_in_its_own_campaign(
    campaigns: CampaignStore, facts: FactStore, reviews: ReviewStore
) -> None:
    campaign, other = _campaign(campaigns), _campaign(campaigns)
    item = _generated(campaigns, campaign)
    fact = facts.add(ME, campaign.id, PRICE)
    with pytest.raises(NotFoundError):
        facts.get(ME, other.id, fact.id)
    with pytest.raises(NotFoundError):
        reviews.approve(ME, other.id, item.id, version=1, brief=BRIEF, settings=BRIEF.digest())


def test_deleting_a_tenant_removes_every_table_of_a_campaign(
    database: Database, campaigns: CampaignStore, facts: FactStore, reviews: ReviewStore
) -> None:
    campaign = _campaign(campaigns)
    item = _generated(campaigns, campaign)
    facts.add(ME, campaign.id, PRICE)
    reviews.approve(ME, campaign.id, item.id, version=1, brief=BRIEF, settings=BRIEF.digest())
    reviews.accept(ME, campaign.id, item.id, key="k", quote="q")
    theirs = _campaign(campaigns, OTHER)
    facts.add(OTHER, theirs.id, PRICE)

    def rows() -> dict[str, list[str]]:
        """The owners of the rows of every table that belongs to somebody."""
        with database.read() as conn:
            tables = [
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            ]
            return {
                table: [row["user_id"] for row in conn.execute(f"SELECT user_id FROM {table}")]
                for table in tables
                if any(c["name"] == "user_id" for c in conn.execute(f"PRAGMA table_info({table})"))
            }

    mine = {name for name, owners in rows().items() if ME.user_id in owners}
    assert {"facts", "approvals", "accepted_notes", "activity"} <= mine
    campaigns.delete_scope(ME)
    left = {name: owners for name, owners in rows().items() if owners}
    assert left == {
        "campaigns": [OTHER.user_id],
        "facts": [OTHER.user_id],
        "activity": [OTHER.user_id] * 2,
    }


def test_what_is_stored_is_plain_data(database: Database, campaigns: CampaignStore) -> None:
    """The log has only what an entry says, so an old one can be read by a later version."""
    _campaign(campaigns)
    with database.read() as conn:
        (row,) = conn.execute("SELECT kind, entry_json FROM activity").fetchall()
    assert (row["kind"], json.loads(row["entry_json"])) == ("created", {})
