"""Stored results: the upgrade, duplicates and overlaps, deleting, targets, tenants."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.domain import Scope
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.performance import Counts, Measurement, PerformanceRow
from campaign_forge.exceptions import CapacityError, ConflictError, NotFoundError
from campaign_forge.storage import (
    MIGRATIONS,
    ActivityStore,
    CampaignStore,
    Database,
    PerformanceStore,
)
from campaign_forge.storage import performance as performance_module

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
TABLES = ("performance_imports", "performance_rows", "campaign_measurement")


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


def _row(day: int, channel: str = "Email", **values: Any) -> PerformanceRow:
    return PerformanceRow(
        day=date(2026, 12, day), channel=channel, **{"impressions": 100, "clicks": 10, **values}
    )


def _add(store: PerformanceStore, campaign: str, *rows: PerformanceRow, name: str = "a.csv") -> str:
    return store.add(ME, campaign, name=name, rows=rows, skipped=0).id


def _clicks(store: PerformanceStore, campaign: str) -> dict[str, int | None]:
    return {row.name: row.clicks for row in store.sums(ME, campaign, "channel")}


# --------------------------------------------------------------------------- #
# The upgrade
# --------------------------------------------------------------------------- #
def test_a_database_without_results_gets_them_and_keeps_its_campaigns(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(m for m in MIGRATIONS if m.number < 5)
    # Written as a row, because the store may know columns of later migrations.
    values = {
        "id": "cmp-1",
        "org_id": ME.org_id,
        "user_id": ME.user_id,
        "name": "Summer",
        "workflow": "ad-pack",
        "status": "draft",
        "brief_json": '{"product_name": "EcoSip"}',
        "skip_steps_json": "[]",
        "revision": 3,
        "created_at": "2026-08-01T10:00:00+00:00",
        "updated_at": "2026-08-01T10:00:00+00:00",
    }
    with (
        contextlib.closing(Database(path, migrations=earlier)) as database,
        database.write() as conn,
    ):
        marks = ", ".join("?" * len(values))
        conn.execute(
            f"INSERT INTO campaigns ({', '.join(values)}) VALUES ({marks})", tuple(values.values())
        )
    with contextlib.closing(sqlite3.connect(path)) as conn:
        names = {n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert not names & set(TABLES)
    with contextlib.closing(Database(path)) as database:
        kept = CampaignStore(database).get(ME, "cmp-1")
        assert (kept.name, kept.revision, kept.brief.product_name) == ("Summer", 3, "EcoSip")
        store = PerformanceStore(database)
        assert store.imports(ME, "cmp-1") == []
        assert store.measurement(ME, "cmp-1") == Measurement()
        _add(store, "cmp-1", _row(1))
    with contextlib.closing(Database(path)) as again:
        assert len(PerformanceStore(again).imports(ME, "cmp-1")) == 1


# --------------------------------------------------------------------------- #
# Imports
# --------------------------------------------------------------------------- #
def test_an_import_is_kept_with_its_rows(store: PerformanceStore, campaign: str) -> None:
    rows = (_row(30, clicks=3), _row(31, clicks=4, tag="Ads-1-V2"), _row(31, "Search", clicks=5))
    saved = store.add(ME, campaign, name="december.csv", rows=rows, skipped=2)
    assert (saved.name, saved.rows, saved.counted, saved.skipped) == ("december.csv", 3, 3, 2)
    assert (saved.first_day, saved.last_day) == (date(2026, 12, 30), date(2026, 12, 31))
    assert store.imports(ME, campaign) == [saved]
    assert [(s.name, s.rows, s.clicks) for s in store.sums(ME, campaign, "channel")] == [
        ("Email", 2, 7),
        ("Search", 1, 5),
    ]
    assert [(s.name, s.clicks) for s in store.sums(ME, campaign, "day")] == [
        ("2026-12-30", 3),
        ("2026-12-31", 9),
    ]
    assert [(s.name, s.clicks) for s in store.sums(ME, campaign, "tag")] == [
        ("", 8),
        ("ads-1-v2", 4),
    ]


def test_the_same_numbers_are_not_saved_twice(store: PerformanceStore, campaign: str) -> None:
    rows = [_row(1), _row(2, spend=12.5)]
    _add(store, campaign, *rows)
    # Another file name, another order of the rows, a whole number written as 12.0.
    again = [_row(2, spend=12.5), _row(1, impressions=100)]
    assert store.same(ME, campaign, again) is not None
    with pytest.raises(ConflictError, match=r"here already: a\.csv, imported on 20"):
        _add(store, campaign, *again, name="copy.csv")
    assert store.same(ME, campaign, [_row(1), _row(2, spend=12.51)]) is None
    assert _clicks(store, campaign) == {"Email": 20}
    # Another campaign can have the same numbers.
    other = _campaign(store._database)
    _add(store, other, *rows)


def test_a_file_that_comes_back_after_a_newer_one_counts_again(
    database: Database, store: PerformanceStore, campaign: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = [_row(1, clicks=10), _row(2, clicks=20)]
    _add(store, campaign, *file)
    _add(store, campaign, _row(1, clicks=1), name="b.csv")
    assert _clicks(store, campaign) == {"Email": 21}
    # It has the numbers of the first import, but these are not the ones that count.
    assert store.same(ME, campaign, file) is None
    # It takes the place of its older copy, so it needs no room of its own, and only the row of
    # b.csv is there to count again.
    assert store.replaced(ME, campaign, file) == 1
    monkeypatch.setattr(performance_module, "MAX_IMPORTS_PER_CAMPAIGN", 2)
    _add(store, campaign, *file, name="again.csv")
    assert _clicks(store, campaign) == {"Email": 30}
    imports = store.imports(ME, campaign)
    assert [(i.name, i.rows, i.counted) for i in imports] == [("again.csv", 2, 2), ("b.csv", 1, 0)]
    with database.read() as conn:
        assert conn.execute("SELECT count(*) FROM performance_rows").fetchone()[0] == 3
    store.delete(ME, campaign, imports[0].id)
    assert _clicks(store, campaign) == {"Email": 1}


def test_a_newer_import_replaces_the_same_day_and_channel(
    store: PerformanceStore, campaign: str
) -> None:
    _add(store, campaign, _row(1, clicks=1), _row(2, clicks=2), _row(2, "Search", clicks=40))
    newer = [_row(2, "EMAIL", clicks=5, tag="email-1-v1"), _row(2, "email", clicks=6), _row(3)]
    assert store.replaced(ME, campaign, newer) == 1
    corrected = _add(store, campaign, *newer)
    # Day 1 of the old file, day 2 and 3 of the new one, and the other channel as before.
    assert sum(clicks or 0 for clicks in _clicks(store, campaign).values()) == 1 + 5 + 6 + 10 + 40
    assert len(store.sums(ME, campaign, "channel")) == 2
    assert [(i.rows, i.counted) for i in store.imports(ME, campaign)] == [(3, 3), (3, 2)]
    # Without the newer file, what it replaced counts again.
    store.delete(ME, campaign, corrected)
    assert _clicks(store, campaign) == {"Email": 3, "Search": 40}


def test_a_deleted_import_leaves_no_rows_and_can_come_back(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    first = _add(store, campaign, _row(1))
    store.delete(ME, campaign, first)
    with database.read() as conn:
        assert conn.execute("SELECT count(*) FROM performance_rows").fetchone()[0] == 0
    with pytest.raises(NotFoundError, match="Import"):
        store.delete(ME, campaign, first)
    _add(store, campaign, _row(1))
    assert _clicks(store, campaign) == {"Email": 10}


def test_the_log_tells_what_was_imported_and_what_was_deleted(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    week = _add(store, campaign, _row(1), name="week 1.csv")
    with pytest.raises(ConflictError):
        _add(store, campaign, _row(1), name="copy.csv")
    store.delete(ME, campaign, week)
    with pytest.raises(NotFoundError):
        store.delete(ME, campaign, week)
    entries, _ = ActivityStore(database).page(ME, campaign, limit=10)
    assert [(e.kind.value, e.by, e.note) for e in entries] == [
        ("import_deleted", "person", "week 1.csv"),
        ("results_imported", "person", "week 1.csv"),
        ("created", "person", ""),
    ]


def test_a_number_that_one_row_lacks_is_missing_in_the_sum(
    store: PerformanceStore, campaign: str
) -> None:
    _add(store, campaign, _row(1, spend=0.0), _row(2), _row(2, "Search", spend=2.0))
    by_channel = {s.name: s for s in store.sums(ME, campaign, "channel")}
    assert by_channel["Email"].spend is None
    assert by_channel["Search"].spend == 2.0
    assert by_channel["Email"].revenue is None
    assert by_channel["Email"].impressions == 200


def test_a_campaign_has_a_limited_number_of_imports(
    store: PerformanceStore, campaign: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(performance_module, "MAX_IMPORTS_PER_CAMPAIGN", 2)
    _add(store, campaign, _row(1))
    _add(store, campaign, _row(2))
    with pytest.raises(CapacityError, match="already has 2 imports"):
        _add(store, campaign, _row(3))
    assert len(store.imports(ME, campaign)) == 2


# --------------------------------------------------------------------------- #
# Targets and the landing page
# --------------------------------------------------------------------------- #
def test_targets_and_the_landing_page_are_kept_one_by_one(
    store: PerformanceStore, campaign: str
) -> None:
    store.set_target(ME, campaign, "ctr", 0.02)
    store.set_landing_url(ME, campaign, "https://example.com/bottle")
    store.set_target(ME, campaign, "cpa", 9)
    assert store.set_target(ME, campaign, "ctr", 0.03).targets == {"ctr": 0.03, "cpa": 9}
    store.set_target(ME, campaign, "cpa", None)
    kept = Measurement(landing_url="https://example.com/bottle", targets={"ctr": 0.03})
    assert store.measurement(ME, campaign) == kept


def test_a_change_moves_the_campaign_up_in_the_list(
    database: Database,
    store: PerformanceStore,
    campaign: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _campaign(database)
    monkeypatch.setattr(performance_module, "now", lambda: "2126-12-29T10:00:00+00:00")
    _add(store, campaign, _row(1))
    assert CampaignStore(database).page(ME, limit=1).rows[0].campaign.id == campaign


# --------------------------------------------------------------------------- #
# Tenants
# --------------------------------------------------------------------------- #
def test_another_tenant_sees_and_changes_nothing(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    mine = _add(store, campaign, _row(1))
    store.set_target(ME, campaign, "ctr", 0.02)
    refused = [
        lambda: store.imports(OTHER, campaign),
        lambda: store.same(OTHER, campaign, [_row(1)]),
        lambda: store.add(OTHER, campaign, name="x", rows=[_row(2)], skipped=0),
        lambda: store.delete(OTHER, campaign, mine),
        lambda: store.measurement(OTHER, campaign),
        lambda: store.set_target(OTHER, campaign, "ctr", None),
        lambda: store.set_landing_url(OTHER, campaign, "https://example.org"),
    ]
    for call in refused:
        with pytest.raises(NotFoundError, match="Campaign"):
            call()
    assert store.sums(OTHER, campaign, "channel") == []
    assert store.replaced(OTHER, campaign, [_row(1)]) == 0
    # An import cannot be reached through another campaign either.
    with pytest.raises(NotFoundError, match="Import"):
        store.delete(ME, _campaign(database), mine)
    assert _clicks(store, campaign) == {"Email": 10}
    assert store.measurement(ME, campaign).targets == {"ctr": 0.02}


def test_deleting_a_tenant_deletes_its_results(
    database: Database, store: PerformanceStore, campaign: str
) -> None:
    theirs = _campaign(database, OTHER)
    store.add(OTHER, theirs, name="x", rows=[_row(1)], skipped=0)
    _add(store, campaign, _row(1))
    store.set_target(ME, campaign, "ctr", 0.02)
    CampaignStore(database).delete_scope(ME)
    with database.read() as conn:
        left = {
            table: [row[0] for row in conn.execute(f"SELECT user_id FROM {table}")]
            for table in TABLES
        }
    assert left == {
        "performance_imports": ["someone-else"],
        "performance_rows": ["someone-else"],
        "campaign_measurement": [],
    }


def test_missing_counts_are_not_zero() -> None:
    assert Counts() == Counts(None, None, None, None, None)
