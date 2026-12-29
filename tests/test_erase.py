"""Deleted text is gone from the files of the database, also while a server has them open."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.audience import AudienceProfile
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.performance import PerformanceRow
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.orchestration.store import SqliteRunStore
from campaign_forge.services import Platform
from campaign_forge.storage import (
    AssistantStore,
    AudienceStore,
    CampaignStore,
    Database,
    PerformanceStore,
    WorkflowStore,
)

ME = Scope.local()
OTHER = Scope(org_id="api", user_id="key-0123456789abcdef")
#: Long enough to need pages of its own, and with a word that is nowhere else.
SECRET = "Zyxwquux lorem ipsum. " * 500
BRAND = BrandProfile(name="EcoSip", voice=SECRET[:500])


@pytest.fixture
def path(tmp_path: Path) -> Iterator[Path]:
    """A database that another program has open all the time."""
    file = tmp_path / "campaign_forge.db"
    with closing(Database(file)), closing(SqliteMemoryStore(file)):
        yield file


def found_in(path: Path) -> list[str]:
    """The files of the database that have the word."""
    files = sorted(file for file in path.parent.glob(path.name + "*") if file.is_file())
    return [file.name for file in files if b"zyxwquux" in file.read_bytes().lower()]


def test_a_deleted_note_is_gone_from_the_index_too(path: Path) -> None:
    with closing(SqliteMemoryStore(path)) as memory:
        assert memory.full_text
        memory.add_document(ME, kind="note", title="Stays", text="Other words. " * 50)
        note = memory.add_document(ME, kind="note", title="Goes", text=SECRET)
        assert found_in(path)
        memory.delete_document(ME, note.id)
        assert found_in(path) == []
        assert [hit.document.title for hit in memory.search(ME, "words")] == ["Stays"]


def test_a_replaced_note_is_gone_with_the_next_deletion(path: Path) -> None:
    with closing(SqliteMemoryStore(path)) as memory:
        memory.add_document(ME, kind="note", title="First", text=SECRET, ref="run-1")
        memory.add_document(ME, kind="note", title="Second", text="Short.", ref="run-1")
        memory.save_brand(ME, BRAND)
        memory.delete_brand(ME, "EcoSip")
        assert found_in(path) == []


def test_an_index_that_is_made_again_has_no_old_words(path: Path) -> None:
    with closing(SqliteMemoryStore(path)) as memory:
        note = memory.add_document(ME, kind="note", title="Goes", text=SECRET)
    with closing(SqliteMemoryStore(path, use_fts=False)) as memory:  # cannot change the index
        memory.delete_document(ME, note.id)
    with closing(SqliteMemoryStore(path)) as memory:
        memory.save_brand(ME, BRAND)
        memory.delete_brand(ME, "EcoSip")
        assert found_in(path) == []


def test_a_brand_a_workflow_and_a_tenant_are_gone(path: Path) -> None:
    with closing(SqliteMemoryStore(path)) as memory, closing(Database(path)) as database:
        campaigns, workflows = CampaignStore(database), WorkflowStore(database)
        kept = campaigns.create(OTHER, name="Theirs", workflow="ad-pack", brief=BriefDraft())
        for _ in range(3):
            memory.save_brand(ME, BRAND)
            memory.delete_brand(ME, "EcoSip")
            assert found_in(path) == []
            workflows.save(ME, "mine", {"description": SECRET}, limit=5)
            assert found_in(path) and workflows.delete(ME, "mine")
            assert found_in(path) == []
            brief = BriefDraft(product_name="Bottle", product_description=SECRET[:1500])
            campaigns.create(ME, name="Mine", workflow="ad-pack", brief=brief)
            workflows.save(ME, "mine", {"description": SECRET}, limit=5)
            memory.add_document(ME, kind="note", title="Goes", text=SECRET)
            assert campaigns.delete_scope(ME) == 1  # and all else in this database
            assert workflows.all(ME) == {}
            assert memory.delete_scope(ME) == 1
            assert found_in(path) == []
        assert campaigns.get(OTHER, kept.id) == kept


def test_a_campaign_is_gone_with_its_texts_and_runs(path: Path) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, provider="fake", memory_db=path, run_store="sqlite"
    )
    platform = Platform(settings, background=False)
    with closing(platform):
        brief = BriefDraft(
            product_name="Bottle",
            product_description=SECRET[:1500],
            target_audience="Commuters",
            goal="Orders",
            tone="Plain",
            channels=["email"],
        )
        campaign = platform.campaigns.create(
            ME, name="Mine", workflow="email-sequence", brief=brief
        )
        platform.campaigns.generate(ME, campaign.id, revision=1)
        platform.assistant.ask(ME, campaign.id, SECRET[:1500])
        assert found_in(path)
        platform.manager.delete(ME, campaign.id)
        assert found_in(path) == []


def test_an_audience_and_a_brand_by_its_key_are_gone(path: Path) -> None:
    with closing(SqliteMemoryStore(path)) as memory, closing(Database(path)) as database:
        audiences = AudienceStore(database)
        audience = audiences.create(ME, AudienceProfile(name="Commuters", description=SECRET[:400]))
        assert found_in(path)
        audiences.delete(ME, audience.id)
        assert found_in(path) == []
        brand = memory.create_brand(ME, BRAND)
        assert found_in(path)
        memory.remove_brand(ME, brand.id)
        assert found_in(path) == []


def test_an_import_of_results_is_gone(path: Path) -> None:
    with closing(Database(path)) as database:
        results = PerformanceStore(database)
        campaign = CampaignStore(database).create(
            ME, name="Mine", workflow="ad-pack", brief=BriefDraft()
        )
        rows = [
            PerformanceRow(day=date(2026, 12, day), channel=SECRET[:9], clicks=day)
            for day in range(1, 32)
        ]
        found = results.add(ME, campaign.id, name="week.csv", rows=rows, skipped=0)
        assert found_in(path)
        results.delete(ME, campaign.id, found.id)
        assert found_in(path) == []


def test_a_conversation_with_the_assistant_is_gone(path: Path) -> None:
    with closing(Database(path)) as database:
        assistant = AssistantStore(database)
        campaign = CampaignStore(database).create(
            ME, name="Mine", workflow="ad-pack", brief=BriefDraft()
        )
        for delete in (
            lambda: assistant.withdraw(ME, "run-1"),
            lambda: assistant.clear(ME, campaign.id),
        ):
            assistant.ask(ME, campaign.id, run_id="run-1", question=SECRET[:1500], about=None)
            assert found_in(path)
            delete()
            assert found_in(path) == []


def test_a_run_in_the_database_is_gone(path: Path) -> None:
    store = SqliteRunStore(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "INSERT INTO runs (org_id, user_id, run_id, created_at, record_json) "
            "VALUES (?, ?, 'run-1', 'now', ?)",
            (ME.org_id, ME.user_id, SECRET),
        )
    assert found_in(path)
    store.delete("run-1", ME)
    assert found_in(path) == []


def test_a_deletion_works_while_somebody_reads_and_says_what_is_left(
    path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Such as a backup of a large database at the same moment."""
    with (
        closing(Database(path)) as database,
        closing(sqlite3.connect(path, isolation_level=None)) as reader,
    ):
        workflows = WorkflowStore(database)
        workflows.save(ME, "mine", {"description": SECRET}, limit=5)
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM custom_workflows").fetchone() == (1,)
        database._conn.execute("PRAGMA busy_timeout = 50")  # instead of 10 seconds
        with caplog.at_level(logging.WARNING):
            assert workflows.delete(ME, "mine") and workflows.all(ME) == {}
        assert "Deleted text is not yet out of the database file" in caplog.text
        assert found_in(path)
        reader.execute("ROLLBACK")
        assert not workflows.delete(ME, "another")
        assert found_in(path) == []
