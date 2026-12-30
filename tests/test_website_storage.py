"""Stored visits: the upgrade, which answer counts for a day, limits, tenants."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from campaign_forge.domain import Scope
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.performance import Limit, PerformanceRow, SiteRow
from campaign_forge.exceptions import CapacityError, ConflictError, NotFoundError
from campaign_forge.storage import (
    MIGRATIONS,
    ActivityStore,
    CampaignStore,
    Database,
    PerformanceStore,
)
from campaign_forge.storage import performance as performance_module
from campaign_forge.storage.performance import visits_digest

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")


@pytest.fixture
def database() -> Iterator[Database]:
    with contextlib.closing(Database()) as opened:
        yield opened


@pytest.fixture
def store(database: Database) -> PerformanceStore:
    return PerformanceStore(database)


def _campaign(database: Database, scope: Scope = ME) -> str:
    brief = BriefDraft(product_name="EcoSip", channels=["email"])
    return CampaignStore(database).create(scope, name="S", workflow="ad-pack", brief=brief).id


@pytest.fixture
def campaign(database: Database) -> str:
    return _campaign(database)


def _visits(day: int, visits: int, tag: str = "ads-1-v1", channel: str = "Facebook") -> SiteRow:
    return SiteRow(
        day=date(2026, 12, day), channel=channel, tag=tag, visits=visits, key_events=visits / 10
    )


def _add(
    store: PerformanceStore,
    campaign: str,
    first: int,
    last: int,
    *rows: SiteRow,
    scope: Scope = ME,
    limits: tuple[Limit, ...] = (),
) -> str:
    return store.add_visits(
        scope,
        campaign,
        source="ga4",
        name="Google Analytics",
        rows=rows,
        days=(date(2026, 12, first), date(2026, 12, last)),
        limits=limits,
        link_names=["summer-sale"],
    ).id


def _by_day(store: PerformanceStore, campaign: str) -> dict[int, int]:
    return {int(row.name[-2:]): row.visits for row in store.visits(ME, campaign, "day")}


def test_imports_from_before_are_files_and_stay_as_they_are(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(m for m in MIGRATIONS if m.number < 10)
    owner = (ME.org_id, ME.user_id, "cmp-1")
    with (
        contextlib.closing(Database(path, migrations=earlier)) as database,
        database.write() as conn,
    ):
        conn.execute(
            "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
            "skip_steps_json, revision, created_at, updated_at) VALUES ('cmp-1', ?, ?, 'S', "
            "'ad-pack', 'draft', '{}', '[]', 1, '2026-08-01T10:00:00+00:00', "
            "'2026-08-01T10:00:00+00:00')",
            owner[:2],
        )
        conn.execute(
            "INSERT INTO performance_imports (id, org_id, user_id, campaign_id, number, name, "
            "digest, row_count, skipped, first_day, last_day, created_at) VALUES ('imp-1', ?, "
            "?, ?, 1, 'old.csv', 'd', 1, 0, '2026-12-01', '2026-12-01', "
            "'2026-12-02T10:00:00+00:00')",
            owner,
        )
        conn.execute(
            "INSERT INTO performance_rows (import_id, org_id, user_id, campaign_id, number, "
            "day, channel, channel_key, tag, clicks) VALUES ('imp-1', ?, ?, ?, 1, "
            "'2026-12-01', 'Facebook', 'facebook', '', 7)",
            owner,
        )
    with contextlib.closing(sqlite3.connect(path)) as raw:
        names = {n for (n,) in raw.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "website_rows" not in names
    with contextlib.closing(Database(path)) as database:
        store = PerformanceStore(database)
        (old,) = store.imports(ME, "cmp-1")
        assert (old.source, old.limits, old.link_names) == ("file", (), ())
        assert (old.name, old.rows, old.counted) == ("old.csv", 1, 1)
        assert [row.clicks for row in store.sums(ME, "cmp-1", "channel")] == [7]
        _add(store, "cmp-1", 1, 2, _visits(1, 30))
        assert [i.source for i in store.imports(ME, "cmp-1")] == ["ga4", "file"]


def test_an_answer_is_kept_with_its_limits(store: PerformanceStore, campaign: str) -> None:
    limits = (Limit(kind="sampled", share=0.4), Limit(kind="unfinished", day=date(2026, 12, 4)))
    rows = (_visits(1, 30), _visits(1, 20, "ads-2-v1", "Search"), _visits(3, 10, "ADS-1-V1"))
    _add(store, campaign, 1, 5, *rows, limits=limits)
    (saved,) = store.imports(ME, campaign)
    assert (saved.source, saved.rows, saved.counted, saved.skipped) == ("ga4", 3, 3, 0)
    # The days that were asked for, not the days with a visit.
    assert (saved.first_day, saved.last_day) == (date(2026, 12, 1), date(2026, 12, 5))
    assert (saved.limits, saved.link_names) == (limits, ("summer-sale",))
    assert [
        (s.name, s.rows, s.visits, s.key_events) for s in store.visits(ME, campaign, "tag")
    ] == [
        ("ads-1-v1", 2, 40, 4),
        ("ads-2-v1", 1, 20, 2),
    ]
    assert [(s.name, s.visits) for s in store.visits(ME, campaign, "channel")] == [
        ("Facebook", 40),
        ("Search", 20),
    ]


def test_the_same_answer_is_not_saved_twice(store: PerformanceStore, campaign: str) -> None:
    rows = [_visits(1, 30), _visits(2, 20)]
    days = (date(2026, 12, 1), date(2026, 12, 2))
    _add(store, campaign, 1, 2, *rows)
    digest = visits_digest("ga4", days, rows[::-1])
    assert store.same_visits(ME, campaign, digest, link_names=["summer-sale"]) is not None
    with pytest.raises(ConflictError, match="here already: Google Analytics, imported on 20"):
        _add(store, campaign, 1, 2, *rows[::-1])
    assert _by_day(store, campaign) == {1: 30, 2: 20}
    # The same rows for more days say something new: nobody came on the third.
    _add(store, campaign, 1, 3, *rows)
    assert _by_day(store, campaign) == {1: 30, 2: 20}


def test_the_newest_answer_about_a_day_counts_for_the_whole_day(
    store: PerformanceStore, campaign: str
) -> None:
    _add(
        store, campaign, 1, 3, _visits(1, 10), _visits(2, 10), _visits(3, 10, "ads-2-v1", "Search")
    )
    days = (date(2026, 12, 3), date(2026, 12, 4))
    assert store.replaced_visits(ME, campaign, days) == 1
    newer = _add(store, campaign, 3, 4, _visits(3, 7), _visits(4, 5))
    # The Search row of day 3 is not in the newer answer, so it does not count any more.
    assert _by_day(store, campaign) == {1: 10, 2: 10, 3: 7, 4: 5}
    assert [s.name for s in store.visits(ME, campaign, "channel")] == ["Facebook"]
    assert [(i.rows, i.counted) for i in store.imports(ME, campaign)] == [(2, 2), (3, 2)]
    store.delete(ME, campaign, newer)
    assert _by_day(store, campaign) == {1: 10, 2: 10, 3: 10}


def test_an_answer_that_covers_an_older_one_takes_its_place(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    _add(store, campaign, 1, 2, _visits(1, 10), _visits(2, 10))
    _add(store, campaign, 2, 4, _visits(3, 20))
    _add(store, campaign, 1, 3, _visits(1, 11), _visits(2, 12), _visits(3, 21))
    # The first is gone, the second still says something about day 4.
    assert [(i.first_day.day, i.last_day.day) for i in store.imports(ME, campaign)] == [
        (1, 3),
        (2, 4),
    ]
    assert _by_day(store, campaign) == {1: 11, 2: 12, 3: 21}
    with database.read() as conn:
        assert conn.execute("SELECT count(*) FROM website_rows").fetchone()[0] == 4


def test_answers_do_not_fill_the_list_of_imports(
    store: PerformanceStore, campaign: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(performance_module, "MAX_IMPORTS_PER_CAMPAIGN", 1)
    for last in range(2, 6):  # every day once more, as a person does
        _add(store, campaign, 1, last, _visits(1, last))
    assert len(store.imports(ME, campaign)) == 1
    # A refused answer deletes nothing.
    with pytest.raises(CapacityError):
        _add(store, campaign, 2, 9, _visits(2, 1))
    assert _by_day(store, campaign) == {1: 5}


def test_files_and_answers_do_not_replace_each_other(
    store: PerformanceStore, campaign: str
) -> None:
    row = PerformanceRow(day=date(2026, 12, 1), channel="Facebook", clicks=9)
    store.add(ME, campaign, name="a.csv", rows=[row], skipped=0)
    assert store.replaced_visits(ME, campaign, (date(2026, 12, 1), date(2026, 12, 1))) == 0
    _add(store, campaign, 1, 1, _visits(1, 30))
    row_again = PerformanceRow(day=date(2026, 12, 1), channel="Facebook", clicks=8)
    assert store.replaced(ME, campaign, [row_again]) == 1
    store.add(ME, campaign, name="b.csv", rows=[row_again], skipped=0)
    assert [s.clicks for s in store.sums(ME, campaign, "channel")] == [8]
    assert _by_day(store, campaign) == {1: 30}
    assert [(i.name, i.counted) for i in store.imports(ME, campaign)] == [
        ("b.csv", 1),
        ("Google Analytics", 1),
        ("a.csv", 0),
    ]


def test_the_log_names_the_service(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    store.delete(ME, campaign, _add(store, campaign, 1, 1, _visits(1, 30)))
    entries, _ = ActivityStore(database).page(ME, campaign, limit=2)
    assert [(e.kind.value, e.note) for e in entries] == [
        ("import_deleted", "Google Analytics"),
        ("results_imported", "Google Analytics"),
    ]
    with database.read() as conn:
        assert conn.execute("SELECT count(*) FROM website_rows").fetchone()[0] == 0


def test_another_tenant_sees_and_changes_nothing(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    mine = _add(store, campaign, 1, 1, _visits(1, 30))
    day = (date(2026, 12, 1), date(2026, 12, 1))
    digest = visits_digest("ga4", day, [_visits(1, 30)])
    for call in (
        lambda: _add(store, campaign, 1, 1, _visits(1, 1), scope=OTHER),
        lambda: store.same_visits(OTHER, campaign, digest),
        lambda: store.delete(OTHER, campaign, mine),
    ):
        with pytest.raises(NotFoundError, match="Campaign"):
            call()
    assert store.visits(OTHER, campaign, "tag") == []
    assert store.replaced_visits(OTHER, campaign, day) == 0
    assert _by_day(store, campaign) == {1: 30}
    # Their own answers do not touch mine, and go with them.
    theirs = _campaign(database, OTHER)
    _add(store, theirs, 1, 1, _visits(1, 5), scope=OTHER)
    CampaignStore(database).delete_scope(ME)
    with database.read() as conn:
        left = [tuple(r) for r in conn.execute("SELECT user_id, visits FROM website_rows")]
    assert left == [("someone-else", 5)]
