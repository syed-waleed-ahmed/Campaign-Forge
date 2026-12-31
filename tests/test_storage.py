"""Campaign storage: migrations on real files, append-only versions, conflicts, tenants."""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.domain import Artifact, ProducedBy, Scope
from campaign_forge.domain.campaign import (
    BriefDraft,
    Campaign,
    CampaignRun,
    CampaignStatus,
    ContentItem,
    VersionOrigin,
)
from campaign_forge.exceptions import (
    CapacityError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
    StorageError,
)
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.orchestration import SqliteRunStore
from campaign_forge.storage import (
    MIGRATIONS,
    CampaignStore,
    Database,
    Migration,
    Output,
    SessionStore,
)
from campaign_forge.storage import campaigns as campaigns_module

#: Written by the released version 2.1.7: a run, its history, a brand and a note.
FILE_2_1_7 = Path(__file__).parent / "data" / "campaign_forge-2.1.7.db"
ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
BRIEF = BriefDraft(product_name="EcoSip", channels=["email"])
#: The migration after the current ones, with a mistake in its second statement.
BROKEN = Migration(
    MIGRATIONS[-1].number + 1, "broken", ("CREATE TABLE half_done (x)", "CREATE TABLE (")
)


def _text(body: str = "Hello", **by: Any) -> Artifact:
    return Artifact(
        kind="content.email_sequence@1",
        data={"body": body},
        produced_by=ProducedBy(agent_id="email_marketing", **by),
    )


@pytest.fixture
def database() -> Any:
    with contextlib.closing(Database()) as opened:
        yield opened


@pytest.fixture
def store(database: Database) -> CampaignStore:
    return CampaignStore(database)


def _campaign(store: CampaignStore, scope: Scope = ME, name: str = "Summer") -> Campaign:
    return store.create(scope, name=name, workflow="email-sequence", brief=BRIEF)


def _generated(
    store: CampaignStore, campaign: Campaign, artifact: Artifact, run_id: str = "run-1"
) -> ContentItem:
    run = store.link_run(ME, campaign.id, run_id, revision=campaign.revision, status="starting")
    store.adopt(ME, run, [Output("email", artifact)], status="completed", settled=True)
    return store.items(ME, campaign.id)[0][0]


# --------------------------------------------------------------------------- #
# Migrations
# --------------------------------------------------------------------------- #
@pytest.fixture
def old_file(tmp_path: Path) -> Path:
    return Path(shutil.copy(FILE_2_1_7, tmp_path / "campaign_forge.db"))


def _contents(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Every row of every ordinary table."""
    with contextlib.closing(sqlite3.connect(path)) as conn:
        names = [n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {
            name: conn.execute(f"SELECT * FROM {name}").fetchall()
            for name in names
            if "_fts" not in name
        }


def test_a_file_of_the_released_version_is_upgraded_and_keeps_its_data(old_file: Path) -> None:
    before = _contents(old_file)
    assert len(before["runs"]) == len(before["brands"]) == 1
    assert len(before["documents"]) == 2
    with contextlib.closing(Database(old_file)) as database:
        campaign = _campaign(CampaignStore(database))
    after = _contents(old_file)
    assert {name: after[name] for name in before} == before
    assert [row[1] for row in after["campaigns"]] == ["local"]
    # What the older parts of the package stored still works on the same file.
    assert SqliteRunStore(old_file).load("run-from-2-1-7", ME).llm_calls == 7
    with SqliteMemoryStore(old_file) as memory:
        assert memory.get_brand(ME, "EcoSip").voice == "plain and practical"
        assert memory.search(ME, "old price")
    with contextlib.closing(Database(old_file)) as again:
        assert CampaignStore(again).get(ME, campaign.id) == campaign


def test_the_file_is_copied_before_it_is_changed(old_file: Path) -> None:
    before = _contents(old_file)
    Database(old_file).close()
    (backup,) = old_file.parent.glob("*.bak")
    assert backup.name.startswith("campaign_forge.db.v0-")
    assert _contents(backup) == before
    Database(old_file).close()  # nothing left to do, so no second copy
    assert [p for p in old_file.parent.iterdir() if ".bak" in p.name] == [backup]


def test_a_new_file_needs_no_backup(tmp_path: Path) -> None:
    path = tmp_path / "new.db"
    Database(path).close()
    assert not list(tmp_path.glob("*.bak"))


@pytest.mark.parametrize("migrations", [(*MIGRATIONS, BROKEN), (BROKEN,)])
def test_a_failed_upgrade_changes_nothing(
    old_file: Path, migrations: tuple[Migration, ...]
) -> None:
    before = _contents(old_file)
    with pytest.raises(StorageError, match="syntax error"):
        Database(old_file, migrations=migrations)
    assert _contents(old_file) == before
    assert [p.name for p in old_file.parent.iterdir()] == ["campaign_forge.db"]
    Database(old_file).close()  # and the right migrations still apply


def test_a_backup_that_cannot_be_written_stops_the_upgrade(
    old_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _contents(old_file)

    def full(*_: object) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr("campaign_forge.storage.database.os.replace", full)
    with pytest.raises(StorageError, match="No space left"):
        Database(old_file)
    assert _contents(old_file) == before


def test_a_file_of_a_newer_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "newer.db"
    later = Migration(99, "later", ("CREATE TABLE later (x)",))
    Database(path, migrations=(*MIGRATIONS, later)).close()
    before = _contents(path)
    with pytest.raises(StorageError, match="format 99.*Upgrade Campaign Forge"):
        Database(path)
    assert _contents(path) == before


def test_two_processes_that_start_together_migrate_once(old_file: Path) -> None:
    problems: list[Exception] = []
    start = threading.Barrier(4)

    def open_it() -> None:
        start.wait()
        try:
            Database(old_file).close()
        except Exception as exc:
            problems.append(exc)

    threads = [threading.Thread(target=open_it) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    assert len(_contents(old_file)["storage_migrations"]) == len(MIGRATIONS)
    assert len(list(old_file.parent.glob("*.bak"))) == 1


def test_reading_goes_on_while_a_write_waits_for_another_process(tmp_path: Path) -> None:
    path = tmp_path / "shared.db"
    database = Database(path)
    store = CampaignStore(database)
    first = store.create(ME, name="First", workflow="ad-pack", brief=BriefDraft())
    other = sqlite3.connect(path, isolation_level=None)
    second = threading.Thread(
        target=store.create,
        args=(ME,),
        kwargs={"name": "Second", "workflow": "ad-pack", "brief": BriefDraft()},
    )
    try:
        other.execute("BEGIN IMMEDIATE")
        second.start()
        while not database._lock.locked():
            time.sleep(0.01)
        assert store.get(ME, first.id).name == "First"
        assert second.is_alive()  # it still waits for the other process
    finally:
        other.execute("ROLLBACK")
        second.join(20)
        other.close()
    assert store.count(ME) == 2
    database.close()


def test_the_queries_of_one_read_see_the_same_moment(tmp_path: Path) -> None:
    database, other = Database(tmp_path / "shared.db"), Database(tmp_path / "shared.db")
    store = CampaignStore(other)
    count = "SELECT count(*) FROM campaigns"
    with database.read() as conn:
        assert conn.execute(count).fetchone()[0] == 0
        store.create(ME, name="Meanwhile", workflow="ad-pack", brief=BriefDraft())
        assert conn.execute(count).fetchone()[0] == 0
    assert CampaignStore(database).count(ME) == 1
    database.close()
    other.close()


def test_a_file_that_is_no_database_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "notes.db"
    path.write_text("These are my notes, not a database. " * 40, encoding="utf-8")
    with pytest.raises(StorageError, match="cannot be used"):
        Database(path)


def test_migrations_are_numbered_in_order() -> None:
    numbers = [m.number for m in MIGRATIONS]
    assert numbers[0] == 1 and numbers == sorted(set(numbers))


def test_a_migration_that_arrives_late_is_still_applied(tmp_path: Path) -> None:
    """Two branches of the program can each add one, and a file may have met them in any order."""
    path = tmp_path / "campaign_forge.db"
    one, two, three = (
        Migration(n, f"number {n}", (f"CREATE TABLE number_{n} (x)",)) for n in (1, 2, 3)
    )
    Database(path, migrations=(one, three)).close()
    Database(path, migrations=(one, two, three)).close()
    contents = _contents(path)
    assert {"number_1", "number_2", "number_3"} <= set(contents)
    assert [row[0] for row in contents["storage_migrations"]] == [1, 2, 3]
    with pytest.raises(StorageError, match="Upgrade Campaign Forge"):
        Database(path, migrations=(one, three))  # it does not know number 2


def test_the_briefs_of_runs_and_workflows_arrive_in_a_file_with_campaigns(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(m for m in MIGRATIONS if m.number < 3)
    moment = "2026-01-29T10:00:00.000000+00:00"
    with (
        contextlib.closing(Database(path, migrations=earlier)) as database,
        database.write() as conn,
    ):
        conn.execute(
            "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
            "skip_steps_json, revision, created_at, updated_at) "
            "VALUES ('cmp-1', 'local', 'local', 'Old', 'email-sequence', 'planned', ?, '[]', "
            "1, ?, ?)",
            (BRIEF.model_dump_json(), moment, moment),
        )
        conn.execute(
            "INSERT INTO campaign_runs (run_id, org_id, user_id, campaign_id, brief_digest, "
            "status, settled, started_at) "
            "VALUES ('run-old', 'local', 'local', 'cmp-1', ?, 'completed', 1, ?)",
            (BRIEF.digest(), moment),
        )
    with contextlib.closing(Database(path)) as database:
        store = CampaignStore(database)
        assert [run.run_id for run in store.runs(ME, "cmp-1")] == ["run-old"]
        assert store.briefs(ME, "cmp-1") == {}  # not known, so its digest is compared
        store.link_run(ME, "cmp-1", "run-new", revision=1, status="starting")
        assert store.briefs(ME, "cmp-1") == {BRIEF.digest(): BRIEF}
        assert store.briefs(OTHER, "cmp-1") == {} and store.runs(OTHER, "cmp-1") == []
        assert [run.run_id for run in store.runs(ME, "cmp-1", limit=1)] == ["run-new"]
    assert list(tmp_path.glob("*.bak"))


# --------------------------------------------------------------------------- #
# Campaigns
# --------------------------------------------------------------------------- #
def test_an_update_needs_the_current_revision(store: CampaignStore) -> None:
    campaign = _campaign(store)
    values: dict[str, Any] = {"workflow": "ad-pack", "brief": BRIEF, "skip_steps": ("ads",)}
    changed = store.update(ME, campaign.id, revision=1, name="Autumn", **values)
    assert (changed.name, changed.workflow, changed.skip_steps) == ("Autumn", "ad-pack", ("ads",))
    assert changed.revision == 2
    with pytest.raises(ConflictError, match="revision 2, yours is 1"):
        store.update(ME, campaign.id, revision=1, name="Winter", **values)
    assert store.get(ME, campaign.id) == changed


def test_an_update_without_a_change_keeps_the_revision(store: CampaignStore) -> None:
    campaign = _campaign(store)
    same = store.update(
        ME,
        campaign.id,
        revision=1,
        name=campaign.name,
        workflow=campaign.workflow,
        brief=campaign.brief,
        skip_steps=(),
    )
    assert same == campaign


def test_pages_follow_each_other_without_gaps(
    store: CampaignStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = []
    for minute in (1, 2, 2, 2, 3):  # a clock can give the same time to several campaigns
        monkeypatch.setattr(
            campaigns_module, "now", lambda m=minute: f"2026-12-29T10:0{m}:00+00:00"
        )
        created.append(_campaign(store).id)
    seen: list[str] = []
    after = None
    while True:
        page = store.page(ME, limit=2, after=after)
        seen += [row.campaign.id for row in page.rows]
        after = page.next
        if after is None:
            break
    assert (seen[0], seen[-1]) == (created[-1], created[0])
    assert sorted(seen) == sorted(created)
    assert store.page(OTHER, limit=2).rows == []


def test_the_number_of_campaigns_is_limited(
    store: CampaignStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(campaigns_module, "MAX_CAMPAIGNS_PER_SCOPE", 1)
    _campaign(store)
    with pytest.raises(CapacityError, match="limit"):
        _campaign(store)
    _campaign(store, OTHER)  # each tenant has its own limit


def test_secrets_are_removed_before_storing() -> None:
    secret = "hunter2-hunter2"
    with contextlib.closing(Database(secrets=[secret])) as database:
        store = CampaignStore(database)
        brief = BriefDraft(product_description=f"Our password is {secret}.")
        campaign = store.create(ME, name=f"Key {secret}", workflow="ad-pack", brief=brief)
        assert campaign.name == "Key [REDACTED]"
        assert campaign.brief.product_description == "Our password is [REDACTED]."
        item = _generated(store, campaign, _text(f"Use {secret} now"))
        assert store.version(ME, item).artifact.data == {"body": "Use [REDACTED] now"}


def test_a_field_that_a_removed_secret_makes_too_long_is_refused() -> None:
    with contextlib.closing(Database(secrets=["12345678"])) as database:
        brief = BriefDraft(goal="12345678" + "x" * 492)
        with pytest.raises(ConfigurationError, match="too long"):
            CampaignStore(database).create(ME, name="A", workflow="ad-pack", brief=brief)


# --------------------------------------------------------------------------- #
# Runs and versions
# --------------------------------------------------------------------------- #
def test_an_output_becomes_a_version_once(store: CampaignStore) -> None:
    campaign = _campaign(store)
    run = store.link_run(ME, campaign.id, "run-1", revision=1, status="starting")
    output = Output("email", _text(provider="groq", model="m"))
    for _ in range(3):  # the hook, then two reads
        store.adopt(ME, run, [output], status="running", settled=False)
    ((item, version),) = store.items(ME, campaign.id)
    assert (item.name, version.number, version.origin) == ("email", 1, VersionOrigin.GENERATED)
    assert version.artifact == output.artifact
    assert version.run_id == "run-1"
    assert version.brief_digest == BRIEF.digest()


def test_two_readers_that_adopt_at_once_make_one_version(tmp_path: Path) -> None:
    path = tmp_path / "campaigns.db"
    databases = [Database(path) for _ in range(4)]
    stores = [CampaignStore(d) for d in databases]
    campaign = _campaign(stores[0])
    run = stores[0].link_run(ME, campaign.id, "run-1", revision=1, status="starting")
    outputs = [Output("email", _text()), Output("copy", _text("Copy"))]
    start = threading.Barrier(len(stores))
    problems: list[Exception] = []

    def adopt(store: CampaignStore) -> None:
        start.wait()
        try:
            store.adopt(ME, run, outputs, status="completed", settled=True)
        except Exception as exc:
            problems.append(exc)

    threads = [threading.Thread(target=adopt, args=(store,)) for store in stores]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    assert [v.number for _, v in stores[0].items(ME, campaign.id)] == [1, 1]
    for database in databases:
        database.close()


def test_a_second_run_adds_versions_to_the_same_items(store: CampaignStore) -> None:
    campaign = _campaign(store)
    item = _generated(store, campaign, _text("first"), "run-1")
    assert _generated(store, campaign, _text("second"), "run-2") == item
    bodies = [v.artifact.data["body"] for v in store.versions(ME, item)]
    assert bodies == ["second", "first"]


def test_only_one_unfinished_run_at_a_time(store: CampaignStore) -> None:
    campaign = _campaign(store)
    run = store.link_run(ME, campaign.id, "run-1", revision=1, status="starting")
    with pytest.raises(ConflictError, match="not over"):
        store.link_run(ME, campaign.id, "run-2", revision=1, status="starting")
    store.unlink_run(ME, "run-1")
    assert store.latest_run(ME, campaign.id) is None
    run = store.link_run(ME, campaign.id, "run-3", revision=1, status="starting")
    store.adopt(ME, run, [], status="cancelled", settled=True)
    with pytest.raises(ConflictError, match="revision"):
        store.link_run(ME, campaign.id, "run-4", revision=2, status="starting")
    store.link_run(ME, campaign.id, "run-5", revision=1, status="starting")
    assert store.run(ME, "run-3") is not None
    assert store.run(ME, "run-4") is None


def test_an_edit_needs_the_newest_version_as_its_base(store: CampaignStore) -> None:
    item = _generated(store, _campaign(store), _text("one"))
    first = store.version(ME, item)
    values: dict[str, Any] = {"origin": VersionOrigin.EDITED, "source": first}
    second = store.add_version(ME, item, _text("two"), base=1, note="Shorter", **values)
    assert (second.number, second.note, second.origin) == (2, "Shorter", VersionOrigin.EDITED)
    with pytest.raises(ConflictError, match="Version 2 was saved"):
        store.add_version(ME, item, _text("mine"), base=1, **values)
    assert store.version(ME, item).artifact.data == {"body": "two"}
    assert store.version(ME, item, 1).artifact.data == {"body": "one"}
    with pytest.raises(NotFoundError):
        store.version(ME, item, 3)


def test_a_text_made_from_a_simulated_one_stays_simulated(store: CampaignStore) -> None:
    item = _generated(store, _campaign(store), _text("one", provider="fake"))
    first = store.version(ME, item)
    edited = store.add_version(
        ME, item, _text("two"), base=1, origin=VersionOrigin.EDITED, source=first
    )
    restored = store.add_version(
        ME, item, first.artifact, base=2, origin=VersionOrigin.RESTORED, source=first
    )
    assert first.simulated and edited.simulated and restored.simulated
    assert (edited.restored_from, restored.restored_from) == (None, 1)


def test_the_number_of_versions_is_limited(
    store: CampaignStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = _generated(store, _campaign(store), _text())
    monkeypatch.setattr(campaigns_module, "MAX_VERSIONS_PER_ITEM", 1)
    with pytest.raises(CapacityError, match="limit"):
        store.add_version(
            ME,
            item,
            _text("two"),
            base=1,
            origin=VersionOrigin.EDITED,
            source=store.version(ME, item),
        )


def test_the_database_itself_refuses_to_change_a_version(
    database: Database, store: CampaignStore
) -> None:
    item = _generated(store, _campaign(store), _text("one"))
    with pytest.raises(StorageError, match="cannot be changed"), database.write() as conn:
        conn.execute("UPDATE content_versions SET artifact_json = '{}'")
    assert store.version(ME, item).artifact.data == {"body": "one"}


def test_the_table_knows_the_brief_of_every_newest_text(store: CampaignStore) -> None:
    campaign = _campaign(store)
    item = _generated(store, campaign, _text("one"))
    (row,) = store.page(ME, limit=10).rows
    assert row.run is not None
    first = campaign.brief.digest()
    assert (row.items, row.run.status) == ((("email", (first,)),), "completed")
    assert row.briefs == {first: campaign.brief}
    changed = BriefDraft(product_name="EcoSip 2", channels=["email"])
    store.update(
        ME,
        campaign.id,
        revision=1,
        name="Summer",
        workflow="email-sequence",
        brief=changed,
        skip_steps=(),
    )
    # An edit of the old text still answers the old brief; what a new run writes does not.
    source = store.version(ME, item)
    store.add_version(ME, item, _text("2"), base=1, origin=VersionOrigin.EDITED, source=source)
    assert store.page(ME, limit=10).rows[0].items == (("email", (first,)),)
    _generated(store, store.get(ME, campaign.id), _text("3"), "run-2")
    (row,) = store.page(ME, limit=10).rows
    second = changed.digest()
    assert row.items == (("email", (second,)),)
    assert row.briefs == {first: campaign.brief, second: changed}


# --------------------------------------------------------------------------- #
# Tenants
# --------------------------------------------------------------------------- #
def test_another_tenant_sees_and_changes_nothing(store: CampaignStore) -> None:
    item = _generated(store, _campaign(store), _text("one"))
    campaign = store.get(ME, item.campaign_id)
    version = store.version(ME, item)
    run = store.run(ME, "run-1")
    assert isinstance(run, CampaignRun)
    assert store.run(OTHER, "run-1") is None
    assert store.latest_run(OTHER, campaign.id) is None
    calls: list[Any] = [
        lambda: store.get(OTHER, campaign.id),
        lambda: store.items(OTHER, campaign.id),
        lambda: store.item(OTHER, campaign.id, item.id),
        lambda: store.version(OTHER, item, 1),
        lambda: store.versions(OTHER, item),
        lambda: store.link_run(OTHER, campaign.id, "run-2", revision=1, status="starting"),
        lambda: store.set_status(OTHER, campaign.id, CampaignStatus.PLANNED),
        lambda: store.adopt(
            OTHER, run, [Output("email", _text("x"))], status="failed", settled=True
        ),
        lambda: store.add_version(
            OTHER, item, _text("x"), base=1, origin=VersionOrigin.EDITED, source=version
        ),
        lambda: store.update(
            OTHER,
            campaign.id,
            revision=1,
            name="Mine",
            workflow="ad-pack",
            brief=BRIEF,
            skip_steps=(),
        ),
    ]
    for call in calls:
        with pytest.raises(NotFoundError):
            call()
    store.unlink_run(OTHER, "run-1")
    assert store.delete_scope(OTHER) == 0
    assert store.get(ME, campaign.id) == campaign
    assert store.run(ME, "run-1") == run
    assert len(store.versions(ME, item)) == 1


def test_an_item_is_only_found_in_its_own_campaign(store: CampaignStore) -> None:
    item = _generated(store, _campaign(store), _text())
    other = _campaign(store, name="Other")
    with pytest.raises(NotFoundError):
        store.item(ME, other.id, item.id)


def test_deleting_a_tenant_removes_every_row(database: Database, store: CampaignStore) -> None:
    sessions = SessionStore(database)
    moment = datetime.now(timezone.utc)
    for scope, token in ((ME, "mine"), (OTHER, "theirs")):
        sessions.add(token, scope, created_at=moment, expires_at=moment + timedelta(days=1))
    _generated(store, _campaign(store), _text())
    _campaign(store, OTHER)
    assert store.count(ME) == store.delete_scope(ME) == 1
    with database.read() as conn:
        left = {
            table: [row["user_id"] for row in conn.execute(f"SELECT user_id FROM {table}")]
            for table in (
                "campaigns",
                "campaign_runs",
                "content_items",
                "content_versions",
                "browser_sessions",
            )
        }
    assert left == {
        "campaigns": ["someone-else"],
        "campaign_runs": [],
        "content_items": [],
        "content_versions": [],
        "browser_sessions": ["someone-else"],
    }


# --------------------------------------------------------------------------- #
# Browser sessions
# --------------------------------------------------------------------------- #
def test_sessions_end_and_can_be_revoked(database: Database) -> None:
    sessions = SessionStore(database)
    start = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    sessions.add("token-1", ME, created_at=start, expires_at=end)
    assert sessions.find("token-1", at=start) == (ME, end, None)
    assert sessions.find("token-2", at=start) is None
    assert sessions.find("token-1", at=end) is None
    sessions.add("token-2", OTHER, created_at=end, expires_at=end + timedelta(hours=1))
    with database.read() as conn:  # the ended session is gone, and no token is stored
        rows = [tuple(row) for row in conn.execute("SELECT * FROM browser_sessions")]
    assert len(rows) == 1
    assert "token-2" not in str(rows)
    sessions.delete("token-2")
    assert sessions.find("token-2", at=end) is None
