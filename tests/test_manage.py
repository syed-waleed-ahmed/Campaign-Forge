"""The campaign table, and copying, archiving and deleting campaigns (ADR-054)."""

from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, ProducedBy, Scope
from campaign_forge.domain.activity import ActivityKind
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.campaign import (
    BriefDraft,
    CampaignDates,
    CampaignStatus,
    VersionOrigin,
)
from campaign_forge.domain.facts import FactDraft, FactKind
from campaign_forge.domain.listing import CampaignQuery, CampaignSort, Position
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import (
    CapacityError,
    ConflictError,
    NotFoundError,
    ProviderAuthError,
    RateLimitedError,
    RunStateError,
)
from campaign_forge.models import MAX_NAME_LEN
from campaign_forge.orchestration import RunStatus
from campaign_forge.providers import FakeProvider
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import Content
from campaign_forge.services.locks import RunLocks
from campaign_forge.storage import (
    MIGRATIONS,
    ActivityStore,
    AssistantStore,
    CampaignStore,
    Database,
    Output,
)
from campaign_forge.storage import campaigns as campaigns_module
from campaign_forge.storage import database as database_module
from campaign_forge.storage.ownership import CAMPAIGN_TABLES, TENANT_TABLES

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


@pytest.fixture
def database() -> Iterator[Database]:
    with contextlib.closing(Database()) as opened:
        yield opened


@pytest.fixture
def store(database: Database) -> CampaignStore:
    return CampaignStore(database)


def _add(
    store: CampaignStore,
    name: str,
    *,
    product: str = "",
    workflow: str = "email-sequence",
    scope: Scope = ME,
) -> str:
    brief = BriefDraft(product_name=product)
    return store.create(scope, name=name, workflow=workflow, brief=brief).id


def _rename(store: CampaignStore, campaign_id: str, name: str) -> None:
    campaign = store.get(ME, campaign_id)
    store.update(
        ME,
        campaign_id,
        revision=campaign.revision,
        name=name,
        workflow=campaign.workflow,
        brief=campaign.brief,
        skip_steps=campaign.skip_steps,
    )


def _names(store: CampaignStore, **query: Any) -> list[str]:
    return [row.campaign.name for row in store.page(ME, CampaignQuery(**query), limit=50).rows]


# --------------------------------------------------------------------------- #
# The table
# --------------------------------------------------------------------------- #
def test_the_table_is_searched_filtered_and_sorted(store: CampaignStore) -> None:
    _add(store, "Spring launch", product="Nordlys lamp")
    ski = _add(store, "Ski trips", product="H\u00fctte Express", workflow="ad-pack")
    store.set_status(ME, ski, CampaignStatus.PLANNED)
    _add(store, "autumn launch", product="Ember stove")
    _add(store, "Theirs: launch", scope=OTHER)
    assert _names(store) == ["autumn launch", "Ski trips", "Spring launch"]
    assert _names(store, sort="name") == ["autumn launch", "Ski trips", "Spring launch"]
    _rename(store, ski, "Winter trips")
    assert _names(store) == ["Winter trips", "autumn launch", "Spring launch"]
    assert _names(store, sort="created") == ["autumn launch", "Winter trips", "Spring launch"]
    # Every word, in the name or the product, in any case, and without its accents.
    assert _names(store, search="LAUNCH") == ["autumn launch", "Spring launch"]
    assert _names(store, search="launch nordlys") == ["Spring launch"]
    assert _names(store, search="hutte winter") == ["Winter trips"]
    assert _names(store, search="H\u00dcTTE") == ["Winter trips"]
    assert _names(store, search="trips launch") == []
    assert _names(store, search="%") == _names(store, search="' OR 1=1 --") == []
    assert _names(store, status=CampaignStatus.PLANNED) == ["Winter trips"]
    assert _names(store, workflow="ad-pack", status=CampaignStatus.DRAFT) == []
    for status in (CampaignStatus.ACTIVE, CampaignStatus.COMPLETED):
        assert _names(store, status=status) == []
        store.set_status(ME, ski, status)
        assert _names(store, status=status) == ["Winter trips"]
    assert _names(store, workflow="email-sequence", search="stove") == ["autumn launch"]


def test_every_connection_to_a_file_can_search_and_sort(tmp_path: Path) -> None:
    """In memory there is one connection. A file may get another one that only reads."""
    with contextlib.closing(Database(tmp_path / "campaign_forge.db")) as file:
        store = CampaignStore(file)
        _add(store, "winter", product="H\u00fctte Express")
        _add(store, "Autumn")
        assert _names(store, sort="name") == ["Autumn", "winter"]
        assert _names(store, search="hutte") == ["winter"]
        with file.write() as conn:
            assert conn.execute("SELECT cf_fold('H\u00dcTTE')").fetchone()[0] == "hutte"


@pytest.mark.parametrize("sort", ["updated", "name", "created"])
def test_a_campaign_that_changes_between_two_pages_is_not_missed(
    store: CampaignStore, sort: CampaignSort
) -> None:
    ids = {name: _add(store, name) for name in "bcdefghijk"}
    query = CampaignQuery(sort=sort)
    seen: dict[str, str] = {}
    rows = 0

    def read(after: Position | None) -> Position | None:
        nonlocal rows
        page = store.page(ME, query, limit=3, after=after)
        rows += len(page.rows)
        seen.update({row.campaign.id: row.campaign.name for row in page.rows})
        return page.next

    after = read(None)
    first = set(seen)
    unseen = [name for name in ids if ids[name] not in seen]
    assert after is not None and len(first) == 3
    # Of what is still to come: one moves to the top of the changes, one to the top of the
    # names, one goes. A new one arrives, and one of the first page changes its name.
    _rename(store, ids[unseen[-1]], f"{unseen[-1]} changed")
    _rename(store, ids[unseen[1]], "a first")
    store.delete(ME, ids[unseen[2]], runs=())
    new = _add(store, "a new")
    _rename(store, next(iter(first)), "z last")
    after = read(after)
    assert after is not None
    _rename(store, ids[unseen[0]], "a second")  # and again between the second and the third
    while after is not None:
        after = read(after)
    left = {row.campaign.id: row.campaign.name for row in store.page(ME, limit=50).rows}
    assert new in left and len(left) == 10
    seen.pop(ids[unseen[2]], None)
    assert seen == left
    assert rows < 20  # what did not change is not sent again


def test_pages_that_nothing_changes_have_no_campaign_twice(store: CampaignStore) -> None:
    for number in range(7):
        _add(store, "Same name" if number % 2 else f"Name {number}")
    sorts: tuple[CampaignSort, ...] = ("updated", "name", "created")
    for sort in sorts:
        seen: list[str] = []
        after: Position | None = None
        while True:
            page = store.page(ME, CampaignQuery(sort=sort), limit=2, after=after)
            seen += [row.campaign.id for row in page.rows]
            after = page.next
            if after is None:
                break
        assert len(seen) == len(set(seen)) == 7


def test_a_clock_that_stands_still_does_not_hide_a_change(monkeypatch: pytest.MonkeyPatch) -> None:
    class Stopped(database_module.datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return cls(2026, 12, 29, 10, tzinfo=tz)

    monkeypatch.setattr(database_module, "datetime", Stopped)
    # Put back at the end: the tests after this one need the real time.
    monkeypatch.setattr(database_module, "_last_moment", database_module._last_moment)
    moments = [database_module.now() for _ in range(3)]
    assert moments == sorted(set(moments))


# --------------------------------------------------------------------------- #
# Copying and archiving
# --------------------------------------------------------------------------- #
def _text(body: str, **by: Any) -> Artifact:
    return Artifact(
        kind="content.email_sequence@1",
        data={"body": body},
        produced_by=ProducedBy(agent_id="email_marketing", **by),
    )


def _with_text(store: CampaignStore, body: str = "Hello") -> str:
    """A campaign with a run and a text in two versions."""
    campaign_id = store.create(ME, name="Summer", workflow="email-sequence", brief=BRIEF).id
    run = store.link_run(ME, campaign_id, f"run-of-{campaign_id}", revision=1, status="starting")
    output = Output("email", _text(body, provider="fake"))
    store.adopt(ME, run, [output], status="completed", settled=True)
    ((item, version),) = store.items(ME, campaign_id)
    store.add_version(
        ME, item, _text(f"{body} again"), base=1, origin=VersionOrigin.EDITED, source=version
    )
    return campaign_id


def _rows_with(database: Database, needle: str) -> dict[str, int]:
    """How many rows of every table contain ``needle`` in any column."""
    with database.read() as conn:
        tables = [
            name
            for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if "_fts" not in name
        ]
        found = {
            table: sum(needle in str(tuple(row)) for row in conn.execute(f"SELECT * FROM {table}"))
            for table in tables
        }
    return {table: count for table, count in found.items() if count}


def test_a_copy_shares_nothing_with_its_source(database: Database, store: CampaignStore) -> None:
    source_id = _with_text(store)
    store.set_status(ME, source_id, CampaignStatus.PLANNED)
    source = store.get(ME, source_id)
    copy = store.duplicate(ME, source_id, name="Autumn", texts={})
    assert (copy.name, copy.status, copy.revision) == ("Autumn", CampaignStatus.DRAFT, 1)
    assert (copy.brief, copy.workflow) == (source.brief, source.workflow)
    assert store.latest_run(ME, copy.id) is None
    ((item, version),) = store.items(ME, copy.id)
    ((old_item, old_version),) = store.items(ME, source_id)
    assert (version.number, version.origin) == (1, VersionOrigin.COPIED)
    assert version.artifact.data == old_version.artifact.data == {"body": "Hello again"}
    assert version.note == "Copied from Summer, version 2"
    assert version.simulated and version.run_id is None
    assert version.brief_digest == old_version.brief_digest
    assert item.id != old_item.id and version.artifact.id != old_version.artifact.id
    assert not _rows_with(database, source_id).keys() & _rows_with(database, copy.id).keys() - {
        "campaigns",
        "content_items",
        "activity",
    }
    # Each goes on alone: an edit of one, and the deletion of the other.
    store.add_version(ME, item, _text("Mine"), base=1, origin=VersionOrigin.EDITED, source=version)
    assert store.version(ME, old_item).artifact.data == {"body": "Hello again"}
    store.delete(ME, source_id, runs=store.runs_of(ME, source_id))
    assert store.version(ME, item).artifact.data == {"body": "Mine"}


def test_a_copy_without_texts_has_only_the_settings(store: CampaignStore) -> None:
    source_id = _with_text(store)
    store.set_archived(ME, source_id, True)
    copy = store.duplicate(ME, source_id, name="Autumn")
    assert store.items(ME, copy.id) == [] and copy.archived_at is None
    assert copy.brief == BRIEF


def test_a_copy_counts_against_the_limit(
    store: CampaignStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_id = _with_text(store)
    monkeypatch.setattr(campaigns_module, "MAX_CAMPAIGNS_PER_SCOPE", 1)
    with pytest.raises(CapacityError, match="limit"):
        store.duplicate(ME, source_id, name="Autumn", texts={})
    assert store.count(ME) == 1


def test_archiving_hides_a_campaign_and_can_be_undone(
    database: Database, store: CampaignStore
) -> None:
    summer, _ = _add(store, "Summer"), _add(store, "Autumn")
    store.set_archived(ME, summer, True)
    hidden = store.get(ME, summer)
    assert hidden.archived_at is not None and hidden.revision == 1
    assert _names(store) == ["Autumn"]
    assert _names(store, archived=True) == ["Summer"]
    store.set_archived(ME, summer, True)  # again changes nothing
    assert store.get(ME, summer) == hidden
    store.set_archived(ME, summer, False)
    assert store.get(ME, summer).archived_at is None
    assert _names(store) == ["Summer", "Autumn"]
    entries, _ = ActivityStore(database).page(ME, summer, limit=10)
    assert [entry.kind for entry in entries] == [
        ActivityKind.UNARCHIVED,
        ActivityKind.ARCHIVED,
        ActivityKind.CREATED,
    ]


# --------------------------------------------------------------------------- #
# Deleting
# --------------------------------------------------------------------------- #
def _columns(conn: sqlite3.Connection) -> dict[str, list[sqlite3.Row]]:
    names = [n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {name: conn.execute(f"PRAGMA table_info({name})").fetchall() for name in names}


def test_every_table_of_a_campaign_or_a_tenant_is_registered(database: Database) -> None:
    """A table that is forgotten here would keep its rows when a campaign is deleted."""
    with database.read() as conn:
        columns = {name: {c["name"] for c in cs} for name, cs in _columns(conn).items()}
    of_campaigns = {
        name for name, has in columns.items() if has & {"campaign_id", "item_id", "content_id"}
    }
    assert of_campaigns == set(CAMPAIGN_TABLES)
    of_tenants = {name for name, has in columns.items() if "org_id" in has} - of_campaigns
    assert of_tenants == set(TENANT_TABLES)


def _fill(database: Database, campaign_id: str, item_id: str, run_id: str) -> None:
    """One more row of the campaign in every registered table, whatever its columns are."""
    known = {
        "org_id": ME.org_id,
        "user_id": ME.user_id,
        "campaign_id": campaign_id,
        "item_id": item_id,
        "run_id": run_id,
    }
    with database.write() as conn:
        for table, columns in _columns(conn).items():
            if table not in CAMPAIGN_TABLES:
                continue
            row = {
                c["name"]: known.get(c["name"], 900 if c["type"] == "INTEGER" else f"x-{table}")
                for c in columns
            }
            conn.execute(
                f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )


def test_deleting_a_campaign_leaves_no_row_in_any_table(
    database: Database, store: CampaignStore
) -> None:
    kept, gone = _with_text(store, "Kept"), _with_text(store, "Gone")
    before = {table: _rows_with(database, kept) for table in ("all",)}
    ((item, _),) = store.items(ME, gone)
    _fill(database, gone, item.id, "run-filled")
    runs = store.runs_of(ME, gone)
    assert runs == {f"run-of-{gone}", "run-filled"}
    assert set(_rows_with(database, gone)) >= {"campaigns", "campaign_runs", "content_items"}
    store.delete(ME, gone, runs=runs)
    for needle in (gone, item.id, "run-filled", "Gone"):
        assert _rows_with(database, needle) == {}
    assert {"all": _rows_with(database, kept)} == before
    with pytest.raises(NotFoundError):
        store.delete(ME, gone, runs=())


def test_deleting_a_tenant_leaves_the_others(database: Database, store: CampaignStore) -> None:
    campaign_id = _with_text(store)
    ((item, _),) = store.items(ME, campaign_id)
    _fill(database, campaign_id, item.id, "run-filled")
    _add(store, "Theirs", scope=OTHER)
    assert store.delete_scope(ME) == 1
    assert _rows_with(database, f"'{ME.user_id}', '{ME.user_id}'") == {}
    assert store.count(OTHER) == 1


def test_a_run_that_started_meanwhile_stops_the_deletion(store: CampaignStore) -> None:
    campaign_id = _with_text(store)
    known = store.runs_of(ME, campaign_id)
    store.link_run(ME, campaign_id, "run-new", revision=1, status="starting")
    with pytest.raises(ConflictError, match="meanwhile"):
        store.delete(ME, campaign_id, runs=known)
    assert store.runs_of(ME, campaign_id) == {*known, "run-new"}


# --------------------------------------------------------------------------- #
# With runs
# --------------------------------------------------------------------------- #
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


@pytest.fixture(params=["json", "sqlite"])
def platform(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[Platform]:
    """Runs finish before ``generate`` returns. With both kinds of run store."""
    built = _platform(tmp_path, run_store=request.param)
    yield built
    built.close()


def _new(platform: Platform, name: str = "Summer", workflow: str = "email-sequence") -> str:
    return platform.campaigns.create(ME, name=name, workflow=workflow, brief=BRIEF).id


def _generate(platform: Platform, campaign_id: str) -> str:
    """Generate, and return the id of the run."""
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.generate(ME, campaign_id, revision=revision)
    run = platform.campaigns.view(ME, campaign_id).run
    assert run is not None
    return run.run.run_id


def _fail(platform: Platform, *failures: Exception) -> None:
    provider = FakeProvider(offline_responder, failures=list(failures))
    platform.engine.router.add_provider("fake", provider)


def test_a_deleted_campaign_takes_its_runs_and_their_history_along(platform: Platform) -> None:
    gone, kept = _new(platform), _new(platform, "Kept")
    old = _generate(platform, gone)
    calm = BRIEF.model_copy(update={"tone": "calm"})
    platform.campaigns.update(ME, gone, revision=1, brief=calm)
    new = _generate(platform, gone)
    assert _taken_from(platform, new) == {old}
    # The brief of this one is the same, and still nothing comes from a run that will go.
    other = _generate(platform, kept)
    assert _taken_from(platform, other) == set()
    assert platform.manager.extent(ME, gone) == campaigns_module.CampaignExtent(
        texts=2, versions=4, runs=2, imports=0, messages=0
    )
    assert len(platform.memory.list_documents(ME, kind="campaign")) == 3
    platform.manager.delete(ME, gone)
    assert [platform.runs.record(run, scope=ME) for run in (old, new)] == [None, None]
    listed = platform.run_views.page(ME, limit=9).lines
    assert [line.summary.run_id for line in listed] == [other]
    assert [d.ref for d in platform.memory.list_documents(ME, kind="campaign")] == [other]
    assert platform.campaigns.view(ME, kept).content
    with pytest.raises(NotFoundError):
        platform.campaigns.view(ME, gone)


def test_a_deleted_campaign_takes_its_requests_and_its_conversation_along(
    platform: Platform,
) -> None:
    gone = _new(platform)
    _generate(platform, gone)
    email = _email(platform, gone)
    platform.refine.refine(ME, gone, email.item.id, base=1, part="", instruction="Shorter")
    platform.assistant.ask(ME, gone, "Is it good?")
    # An answer is written by a run too, but that is not kept, so it is not counted as one.
    assert platform.manager.extent(ME, gone) == campaigns_module.CampaignExtent(
        texts=2, versions=3, runs=2, imports=0, messages=1
    )
    platform.manager.delete(ME, gone)
    assert platform.run_views.page(ME, limit=9).lines == []
    with platform._database.read() as conn:
        for table in CAMPAIGN_TABLES:
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


def test_a_campaign_can_be_deleted_while_the_assistant_answers(tmp_path: Path) -> None:
    live = _platform(tmp_path, background=True)
    with contextlib.closing(live):
        campaign_id = _new(live)
        go = threading.Event()

        def respond(request: CompletionRequest) -> str:
            assert go.wait(30)
            return offline_responder(request)

        live.engine.router.add_provider("fake", FakeProvider(respond))
        live.assistant.ask(ME, campaign_id, "Change the tone to calm")
        live.manager.delete(ME, campaign_id)
        go.set()
        assert live.assistant.runs.wait(30)
        store = AssistantStore(live._database)
        with pytest.raises(NotFoundError):  # one that was sent at that moment
            store.ask(ME, campaign_id, question="Late", about=None, run_id="run-late")
        assert store.turns(ME, campaign_id, limit=9) == ([], 0)
        assert store.proposals(ME, campaign_id) == []


def _taken_from(platform: Platform, run_id: str) -> set[str]:
    """The earlier runs that did steps of this one."""
    record = platform.runs.record(run_id, scope=ME)
    assert record is not None and record.status.value == "completed"
    return {state.reused_from for state in record.steps.values() if state.reused_from}


def test_a_run_in_another_process_keeps_its_campaign(platform: Platform) -> None:
    campaign_id = _new(platform)
    run_id = _generate(platform, campaign_id)
    elsewhere = RunLocks(_locks_of(platform)).acquire(run_id)
    assert elsewhere is not None
    with pytest.raises(ConflictError, match="wait until it is over"):
        platform.manager.delete(ME, campaign_id)
    with pytest.raises(RunStateError, match="another process"):  # it starts at that moment
        platform.runs.delete(run_id, scope=ME)
    assert platform.runs.record(run_id, scope=ME) is not None
    elsewhere.release()
    platform.manager.delete(ME, campaign_id)
    assert platform.runs.record(run_id, scope=ME) is None


def test_a_crash_during_a_run_does_not_keep_the_campaign_for_ever(platform: Platform) -> None:
    """The record says "running", and the file of the lock is there. Nobody holds it."""
    campaign_id = _new(platform)
    run_id = _generate(platform, campaign_id)
    record = platform.runs.record(run_id, scope=ME)
    assert record is not None
    record.status = RunStatus.RUNNING
    platform.engine.store.save(record)
    left = _locks_of(platform) / f"{run_id}.lock"
    left.parent.mkdir(exist_ok=True)
    left.touch()
    platform.manager.delete(ME, campaign_id)
    assert platform.runs.record(run_id, scope=ME) is None and not left.exists()


def _locks_of(platform: Platform) -> Path:
    path = platform.settings.memory_db
    return path.with_name(f"{path.name}.running")


def test_a_copy_writes_its_texts_with_calls_of_its_own(platform: Platform) -> None:
    source = _new(platform)
    _generate(platform, source)
    assert platform.campaigns.plan(ME, source).expected_calls == 0
    plan = platform.campaigns.plan(ME, platform.manager.duplicate(ME, source, texts=True).id)
    assert plan.expected_calls == plan.all_calls > 0
    # They are there and fit the brief, but no run of the copy has written them.
    assert [(text.change, text.edited) for text in plan.deliverables] == [("written", False)] * 2


def test_a_copy_keeps_its_texts_when_the_source_is_deleted(platform: Platform) -> None:
    source = _new(platform)
    _generate(platform, source)
    copy = platform.manager.duplicate(ME, source, texts=True)
    assert copy.name == "Summer (copy)"
    before = platform.campaigns.view(ME, copy.id).content
    platform.manager.delete(ME, source)
    after = platform.campaigns.view(ME, copy.id)
    assert after.content == before and len(before) == 2
    _generate(platform, copy.id)  # and it generates like any other campaign
    assert {c.version.number for c in platform.campaigns.view(ME, copy.id).content} == {2}


def test_the_name_of_a_copy_fits(platform: Platform) -> None:
    source = _new(platform, "x" * MAX_NAME_LEN)
    assert platform.manager.duplicate(ME, source).name == "x" * (MAX_NAME_LEN - 7) + " (copy)"
    assert platform.manager.duplicate(ME, source, name="Mine").name == "Mine"


def test_a_copy_has_the_texts_that_were_not_taken_over_yet(platform: Platform) -> None:
    platform.runs._listeners.clear()  # as if the process died before
    source = _new(platform)
    platform.campaigns.generate(ME, source, revision=1)
    copy = platform.manager.duplicate(ME, source, texts=True)
    assert len(platform.campaigns.view(ME, copy.id).content) == 2


def test_a_copy_has_the_facts_but_no_decision_and_no_date(platform: Platform) -> None:
    source = _new(platform)
    _generate(platform, source)
    price = FactDraft(label="Price", kind=FactKind.PRICE, value="29 EUR", source="Shop")
    fact = platform.facts.add(ME, source, price)
    platform.facts.update(
        ME, source, fact.id, price.model_copy(update={"value": "35 EUR"}), revision=1
    )
    view = platform.campaigns.view(ME, source)
    dates = CampaignDates(start=date(2026, 6, 1), end=date(2026, 6, 30))
    platform.campaigns.update(ME, source, revision=view.campaign.revision, dates=dates)
    text = view.content[0]
    platform.launch.approve(ME, source, text.item.id, version=1)
    platform.facts.accept(ME, source, text.item.id, "29 EUR")
    platform.results.add(ME, source, b"Day,Channel,Clicks\n2026-06-02,Email,3", name="june.csv")
    platform.results.set_target(ME, source, "clicks", 100)
    platform.results.set_landing_url(ME, source, "https://example.com/bottle")

    copy = platform.manager.duplicate(ME, source, texts=True)
    copied = platform.campaigns.view(ME, copy.id)
    (line,) = platform.facts.view(ME, copy.id).lines
    assert (line.fact.label, line.fact.value, line.fact.former) == ("Price", "35 EUR", ("29 EUR",))
    assert (line.fact.revision, line.fact.source) == (1, "Shop") and line.fact.id != fact.id
    assert copy.dates == CampaignDates()
    assert [content.approval for content in copied.content] == [None, None]
    assert copied.review.accepted == () and platform.campaigns.view(ME, source).review.accepted
    ((entry,), _) = platform.reviews.activity(ME, copy.id, limit=10)
    assert (entry.kind, entry.by, entry.copy_of) == (ActivityKind.CREATED, "person", "Summer")
    # The links lead to the same page, and nothing is measured yet.
    assert platform.results.landing_url(ME, copy.id) == "https://example.com/bottle"
    results = platform.results.view(ME, copy.id)
    assert (results.imports, results.targets, results.total) == ((), (), None)
    assert platform.manager.extent(ME, source).imports == 1
    assert platform.manager.extent(ME, copy.id).imports == 0
    # The facts go on alone too.
    platform.facts.remove(ME, copy.id, line.fact.id, revision=1)
    assert len(platform.facts.view(ME, source).lines) == 1


def test_a_copy_has_no_conversation_and_nothing_that_waits(platform: Platform) -> None:
    source = _new(platform)
    _generate(platform, source)
    email = _email(platform, source)
    platform.refine.offer(ME, source, email.item.id, base=1, part="emails.0.subject")
    platform.refine.refine(ME, source, email.item.id, base=1, part="", instruction="Shorter")
    platform.assistant.ask(ME, source, "Change the tone to calm")
    assert platform.assistant.conversation(ME, source).turns[0].proposals
    assert platform.refine.about(ME, source, email.item.id).offers

    copy = platform.manager.duplicate(ME, source, texts=True).id
    copied = _email(platform, copy)
    assert copied.version.artifact.data == _email(platform, source).version.artifact.data
    assert copied.newest == 1 and platform.campaigns.view(ME, copy).run is None
    assert platform.assistant.conversation(ME, copy).turns == ()
    about = platform.refine.about(ME, copy, copied.item.id)
    assert (about.offers, about.outcome) == ((), None)
    # Its writer has not run in this campaign, so nothing can be asked of it yet.
    assert about.refused is not None and "copy from another campaign" in about.refused
    assert "change_of" not in str(platform.campaigns.plan(ME, copy))
    _generate(platform, copy)
    assert platform.refine.about(ME, copy, copied.item.id).refused is None


def test_a_copy_keeps_the_options_of_the_brief_and_the_language_of_its_texts(
    platform: Platform,
) -> None:
    source = _new(platform)
    brand = platform.brands.create(ME, BrandProfile(name="Eco", voice="Calm")).brand
    brief = BRIEF.model_copy(update={"language": "it", "duration_weeks": 4})
    platform.campaigns.update(ME, source, revision=1, brief=brief, brand_id=brand.id)
    _generate(platform, source)
    copy = platform.manager.duplicate(ME, source, texts=True)
    assert (copy.brief, copy.brand_id) == (brief, brand.id)
    copied = _email(platform, copy.id)
    assert copied.version.artifact.language == "it" and copied.outdated_by == ()
    english = brief.model_copy(update={"language": "en"})
    platform.campaigns.update(ME, copy.id, revision=1, brief=english)
    assert _email(platform, copy.id).outdated_by == ("brief",)


def _email(platform: Platform, campaign_id: str) -> Content:
    view = platform.campaigns.view(ME, campaign_id)
    return next(content for content in view.content if content.item.name == "email")


def test_a_copied_text_is_as_outdated_as_its_source(platform: Platform) -> None:
    """The copy knows no earlier brief, so it could not see that a change does not matter."""
    source = _new(platform, workflow="full-campaign")
    _generate(platform, source)

    def outdated(campaign_id: str) -> set[str]:
        content = platform.campaigns.view(ME, campaign_id).content
        return {text.item.name for text in content if text.outdated}

    def change(**fields: Any) -> None:
        now = platform.campaigns.view(ME, source).campaign
        brief = now.brief.model_copy(update=fields)
        platform.campaigns.update(ME, source, revision=now.revision, brief=brief)

    change(tone="dry")
    copy = platform.manager.duplicate(ME, source, texts=True)
    assert outdated(copy.id) == outdated(source) == {"copy", "ads", "social", "email", "visuals"}
    # Someone read the email again and approved it. The copy is not approved, but right too.
    email = next(c for c in platform.campaigns.view(ME, source).content if c.item.name == "email")
    platform.launch.approve(ME, source, email.item.id, version=email.newest)
    copy = platform.manager.duplicate(ME, source, texts=True)
    assert outdated(copy.id) == outdated(source) == {"copy", "ads", "social", "visuals"}


def test_a_campaign_is_not_deleted_while_its_run_is_active(tmp_path: Path) -> None:
    live = _platform(tmp_path, background=True)
    reached, go = threading.Event(), threading.Event()

    def respond(request: Any) -> str:
        reached.set()
        go.wait(20)
        return offline_responder(request)

    try:
        live.engine.router.add_provider("fake", FakeProvider(respond))
        campaign_id = _new(live)
        live.campaigns.generate(ME, campaign_id, revision=1)
        assert reached.wait(20)
        with pytest.raises(ConflictError, match="Cancel it"):
            live.manager.delete(ME, campaign_id)
        live.campaigns.cancel(ME, campaign_id)
        go.set()
        live.manager.delete(ME, campaign_id)  # it waits for the run to stop
        with pytest.raises(NotFoundError):
            live.campaigns.view(ME, campaign_id)
        assert live.executions(ME).runs == []
    finally:
        go.set()
        live.close()


def test_a_paused_run_does_not_hold_the_campaign(platform: Platform) -> None:
    campaign_id = _new(platform)
    _fail(platform, RateLimitedError("slow down", retry_after=5.0))
    run_id = _generate(platform, campaign_id)
    platform.manager.delete(ME, campaign_id)
    assert platform.runs.record(run_id, scope=ME) is None


# --------------------------------------------------------------------------- #
# What needs a person
# --------------------------------------------------------------------------- #
def _attention(platform: Platform) -> list[tuple[str, str]]:
    return [(entry.campaign.name, entry.reason) for entry in platform.manager.attention(ME)]


def test_only_campaigns_that_wait_for_a_person_are_listed(platform: Platform) -> None:
    assert _attention(platform) == []
    _generate(platform, _new(platform, "Fine"))
    _new(platform, "Draft")
    assert _attention(platform) == []

    outdated = _new(platform, "Outdated")
    _generate(platform, outdated)
    brief = BRIEF.model_copy(update={"goal": "sell more"})
    platform.campaigns.update(ME, outdated, revision=1, brief=brief)
    _fail(platform, ProviderAuthError("bad key", provider="fake"))
    _generate(platform, _new(platform, "Failed"))
    _fail(platform, RateLimitedError("slow down", retry_after=5.0))
    paused = _new(platform, "Paused")
    _generate(platform, paused)
    assert _attention(platform) == [
        ("Paused", "paused"),
        ("Failed", "failed"),
        ("Outdated", "outdated"),
    ]
    details = {e.campaign.name: (e.outdated, e.detail) for e in platform.manager.attention(ME)}
    assert details["Outdated"] == (2, None)
    assert details["Paused"] == (0, "rate limited")
    assert platform.manager.attention(OTHER) == []

    platform.campaigns.resume(ME, paused)
    platform.manager.set_archived(ME, outdated, True)
    assert _attention(platform) == [("Failed", "failed")]


@pytest.mark.parametrize("status", [CampaignStatus.ACTIVE, CampaignStatus.COMPLETED])
def test_a_live_campaign_needs_a_person_only_for_a_run_that_waits(
    platform: Platform, status: CampaignStatus
) -> None:
    """Whoever takes it live has decided about its texts and about a run that failed."""
    ids = {name: _new(platform, name) for name in ("Outdated", "Failed", "Paused")}
    _generate(platform, ids["Outdated"])
    brief = BRIEF.model_copy(update={"goal": "sell more"})
    platform.campaigns.update(ME, ids["Outdated"], revision=1, brief=brief)
    _fail(platform, ProviderAuthError("bad key", provider="fake"))
    _generate(platform, ids["Failed"])
    _fail(platform, RateLimitedError("slow down", retry_after=5.0))
    _generate(platform, ids["Paused"])
    assert len(_attention(platform)) == 3
    for campaign_id in ids.values():
        platform.campaigns._store.set_status(ME, campaign_id, status)
    assert _attention(platform) == [("Paused", "paused")]


def test_every_waiting_campaign_is_found_once(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Looking at a run can change its campaign, which moves it in the table meanwhile."""
    monkeypatch.setattr("campaign_forge.services.manage._PAGE", 1)
    platform.runs._listeners.clear()
    for number in range(3):
        _fail(platform, ProviderAuthError("bad key", provider="fake"))
        campaign_id = _new(platform, f"Failed {number}")
        platform.campaigns.generate(ME, campaign_id, revision=1)
    assert sorted(_attention(platform)) == [(f"Failed {n}", "failed") for n in range(3)]


def test_a_run_that_waits_for_an_approval_comes_first(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail(platform, ProviderAuthError("bad key", provider="fake"))
    _generate(platform, _new(platform, "Failed"))
    waiting = _new(platform, "Waiting")
    _fail(platform, RateLimitedError("slow down", retry_after=5.0))
    _generate(platform, waiting)
    state = platform.campaigns.state

    def approval(scope: Scope, campaign_id: str) -> Any:
        found = state(scope, campaign_id)
        if campaign_id == waiting:
            object.__setattr__(found, "status", "waiting_for_approval")
        return found

    monkeypatch.setattr(platform.campaigns, "state", approval)
    assert _attention(platform) == [("Waiting", "approval"), ("Failed", "failed")]


# --------------------------------------------------------------------------- #
# Tenants and upgrades
# --------------------------------------------------------------------------- #
def test_another_tenant_can_do_nothing_with_a_campaign(platform: Platform) -> None:
    campaign_id = _new(platform)
    run_id = _generate(platform, campaign_id)
    before = platform.campaigns.view(ME, campaign_id)
    manager = platform.manager
    calls: list[Callable[[], object]] = [
        lambda: manager.duplicate(OTHER, campaign_id, texts=True),
        lambda: manager.duplicate(OTHER, campaign_id),
        lambda: manager.set_archived(OTHER, campaign_id, True),
        lambda: manager.extent(OTHER, campaign_id),
        lambda: manager.delete(OTHER, campaign_id),
    ]
    for call in calls:
        with pytest.raises(NotFoundError):
            call()
    platform.runs.delete(run_id, scope=OTHER)  # nothing there for them, so nothing happens
    assert platform.campaigns.view(ME, campaign_id) == before
    assert before.run is not None and before.run.record is not None
    assert len(platform.memory.list_documents(ME, kind="campaign")) == 1


def test_campaigns_of_the_version_before_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "campaigns.db"
    earlier = tuple(m for m in MIGRATIONS if m.number < 4)
    with contextlib.closing(Database(path, migrations=earlier)) as old, old.write() as conn:
        conn.execute(
            "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
            "skip_steps_json, revision, created_at, updated_at) VALUES "
            "('cmp-1', 'local', 'local', 'Summer', 'ad-pack', 'planned', ?, '[]', 3, "
            "'2026-12-01T10:00:00.000000+00:00', '2026-12-02T10:00:00.000000+00:00')",
            (BRIEF.model_dump_json(),),
        )
    with contextlib.closing(Database(path)) as new:
        store = CampaignStore(new)
        campaign = store.get(ME, "cmp-1")
        assert (campaign.name, campaign.revision, campaign.brief) == ("Summer", 3, BRIEF)
        assert (campaign.archived_at, campaign.brand_id, campaign.audience) == (None, None, None)
        assert _names(store, search="ecosip") == ["Summer"]
    assert len(list(tmp_path.glob("*.bak"))) == 1
