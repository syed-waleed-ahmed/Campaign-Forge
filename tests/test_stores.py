"""Lists of runs, damaged records, checkpoints only on changes, and an unusable history."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from campaign_forge import cli
from campaign_forge.core import InputSpec, RunContext
from campaign_forge.domain import Artifact, Scope
from campaign_forge.exceptions import MemoryStoreError, RunNotFoundError, RunStoreError
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.orchestration import (
    InMemoryRunStore,
    JsonFileRunStore,
    RunRecord,
    RunStatus,
    RunStore,
    SqliteRunStore,
)
from campaign_forge.orchestration import store as store_module
from campaign_forge.orchestration.store import SUMMARY_CACHE
from campaign_forge.services.runs import RunService
from campaign_forge.ui.views import unreadable_notice

from .orchestration_helpers import INPUT_KIND, make_agent, make_engine, step, topic, workflow

LOCAL = Scope.local()
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
KINDS = ["memory", "file", "sqlite"]


def _record(run_id: str, minutes: int = 0) -> RunRecord:
    engine, _ = make_engine(make_agent("a"))
    record = engine.start(workflow(step("a", "a"), outputs={"out": "step:a"}), topic()).record
    return record.model_copy(
        update={"run_id": run_id, "created_at": START + timedelta(minutes=minutes)}
    )


def _open(kind: str, tmp_path: Path) -> RunStore:
    if kind == "memory":
        return InMemoryRunStore()
    if kind == "file":
        return JsonFileRunStore(tmp_path / "runs")
    return SqliteRunStore(tmp_path / "runs.db")


def _damage(kind: str, tmp_path: Path, run_id: str) -> None:
    if kind == "file":
        (path,) = (tmp_path / "runs").rglob(f"{run_id}.json")
        path.write_bytes(path.read_bytes()[:200] + b"\xff")
        return
    conn = sqlite3.connect(tmp_path / "runs.db")
    with conn:  # a row of an earlier version has no summary
        conn.execute(
            "UPDATE runs SET record_json = '{\"run_id\": ', summary_json = NULL WHERE run_id = ?",
            (run_id,),
        )
    conn.close()


@pytest.mark.parametrize("kind", KINDS)
def test_summaries_come_newest_first_and_in_pages(kind: str, tmp_path: Path) -> None:
    store = _open(kind, tmp_path)
    for minutes, run_id in enumerate(["first", "second", "third"]):
        store.save(_record(run_id, minutes))
    page = store.list_summaries(LOCAL)
    assert [r.run_id for r in page.runs] == ["third", "second", "first"]
    assert (page.total, page.unreadable) == (3, ())
    run = page.runs[0]
    assert run.workflow == "test-flow@1.0.0" and run.workflow_name == "Test flow"
    assert run.status is RunStatus.COMPLETED and list(run.outputs) == ["out"]
    assert run.as_dict() == store.load("third", LOCAL).summary()

    page = store.list_summaries(LOCAL, limit=1, offset=1)
    assert [r.run_id for r in page.runs] == ["second"] and page.total == 3
    assert store.list_summaries(LOCAL, offset=3).runs == []
    assert store.list_summaries(Scope(org_id="acme", user_id="u1")).total == 0


@pytest.mark.parametrize("kind", ["file", "sqlite"])
def test_one_damaged_run_does_not_hide_the_others(
    kind: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = _open(kind, tmp_path)
    for run_id in ("good", f"bad-{kind}", "fine"):
        store.save(_record(run_id))
    _damage(kind, tmp_path, f"bad-{kind}")
    with caplog.at_level(logging.WARNING, logger="campaign_forge"):
        page = store.list_summaries(LOCAL)
        store.list_summaries(LOCAL)
    assert {r.run_id for r in page.runs} == {"good", "fine"}
    assert (page.unreadable, page.total) == ((f"bad-{kind}",), 3)
    assert caplog.text.count("left out of the list") == 1  # once, not for every list
    assert {r.run_id for r in store.list_runs(LOCAL)} == {"good", "fine"}
    with pytest.raises(RunStoreError, match="cannot be read"):
        store.load(f"bad-{kind}", LOCAL)
    assert f"bad-{kind}" in str(unreadable_notice(page))
    store.delete(f"bad-{kind}", LOCAL)
    assert unreadable_notice(store.list_summaries(LOCAL)) is None


@pytest.mark.parametrize("kind", ["file", "sqlite"])
def test_a_list_reads_no_whole_record_twice(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _open(kind, tmp_path)
    for n in range(4):
        store.save(_record(f"run-{n}", n))
    store.list_summaries(LOCAL)
    parsed: list[str] = []
    original = store_module._parse

    def counting(run_id: str, raw: str) -> RunRecord:
        parsed.append(run_id)
        return original(run_id, raw)

    monkeypatch.setattr(store_module, "_parse", counting)
    assert len(_open(kind, tmp_path).list_summaries(LOCAL).runs) == 4
    assert parsed == []
    # A run that changed is never shown from an old summary.
    changed = _record("run-2", 2)
    changed.status_reason = "changed"
    store.save(changed)
    page = store.list_summaries(LOCAL)
    assert [r.status_reason for r in page.runs] == [None, "changed", None, None]
    assert parsed == (["run-2"] if kind == "file" else [])


def test_the_summary_cache_is_only_a_cache(tmp_path: Path) -> None:
    store = JsonFileRunStore(tmp_path / "runs")
    store.save(_record("one"))
    store.save(_record("two", 1))
    store.list_summaries(LOCAL)
    (cache,) = (tmp_path / "runs").rglob(SUMMARY_CACHE)
    assert set(json.loads(cache.read_text(encoding="utf-8"))["runs"]) == {"one", "two"}
    for broken in ("not json", "[]", '{"version": 0, "runs": {}}', '{"version": 1, "runs": 5}'):
        cache.write_text(broken, encoding="utf-8")
        assert len(store.list_summaries(LOCAL).runs) == 2
    store.delete("one", LOCAL)
    assert "one" not in cache.read_text(encoding="utf-8")  # nothing of a deleted run is kept
    store.delete("two", LOCAL)
    assert not cache.exists()


def test_a_database_of_an_earlier_version_gets_its_summaries(tmp_path: Path) -> None:
    path = tmp_path / "runs.db"
    conn = sqlite3.connect(path)
    with conn:
        conn.execute(
            "CREATE TABLE runs (org_id TEXT NOT NULL, user_id TEXT NOT NULL, "
            "run_id TEXT NOT NULL, created_at TEXT NOT NULL, record_json TEXT NOT NULL, "
            "PRIMARY KEY (org_id, user_id, run_id))"
        )
        old = _record("old-run")
        conn.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
            (
                old.scope.org_id,
                old.scope.user_id,
                old.run_id,
                old.created_at.isoformat(),
                old.model_dump_json(),
            ),
        )
    store = SqliteRunStore(path)
    assert [r.run_id for r in store.list_summaries(LOCAL).runs] == ["old-run"]
    assert conn.execute("SELECT count(*) FROM runs WHERE summary_json IS NULL").fetchone() == (0,)
    conn.close()
    assert SqliteRunStore(path).load("old-run", LOCAL).run_id == "old-run"


def test_a_run_is_saved_when_it_changes_and_not_while_it_waits() -> None:
    class Counting(InMemoryRunStore):
        saves = 0

        def save(self, record: RunRecord) -> None:
            self.saves += 1
            super().save(record)

    def slow(inputs: Mapping[str, Artifact], ctx: RunContext) -> str:
        time.sleep(0.8)  # more than three looks of the run loop
        return "done"

    store = Counting()
    engine, _ = make_engine(
        make_agent("slow", inputs=(InputSpec(name="topic", kind=INPUT_KIND),), behaviour=slow),
        store=store,
    )
    definition = workflow(step("a", "slow", inputs={"topic": "input:topic"}))
    result = engine.start(definition, topic())
    assert result.ok
    # Accepted, step started, step finished, run finished.
    assert store.saves == 4
    assert store.load(result.record.run_id, LOCAL) == result.record


def test_a_history_that_cannot_be_written_never_fails_a_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "memory.db"
    engine, _ = make_engine(make_agent("a"))
    with SqliteMemoryStore(path) as memory:
        memory._conn.execute("PRAGMA busy_timeout = 0")
        other = sqlite3.connect(path)
        other.execute("BEGIN IMMEDIATE")
        service = RunService(engine, memory, background=True)
        with caplog.at_level(logging.WARNING, logger="campaign_forge"):
            run_id = service.start(workflow(step("a", "a")), topic(), scope=LOCAL)
            assert service.wait(10)
        with pytest.raises(MemoryStoreError, match="locked"):
            memory.add_document(LOCAL, "note", "Title", "text")
        other.close()
        record = service.record(run_id, scope=LOCAL)
        assert record is not None and record.status is RunStatus.COMPLETED
        assert service.error(run_id, scope=LOCAL) is None
        assert "is not in the campaign history" in caplog.text
        assert memory.counts(LOCAL)["campaign"] == 0


def test_a_file_that_is_no_database_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    path.write_text("just a text file, long enough to have a wrong header" * 20, encoding="utf-8")
    with pytest.raises(MemoryStoreError, match="cannot be used"):
        SqliteMemoryStore(path)


def test_the_command_line_names_damaged_runs_and_forgets_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CF_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    store = JsonFileRunStore(tmp_path / "runs")
    store.save(_record("good"))
    store.save(_record("broken"))
    _damage("file", tmp_path, "broken")
    assert cli.main(["runs", "list", "--json"]) == 0
    printed = capsys.readouterr()
    assert [r["run_id"] for r in json.loads(printed.out)] == ["good"]
    assert "1 stored run(s) cannot be read: broken" in printed.err
    assert cli.main(["runs", "show", "broken"]) == 1
    assert "cannot be read" in "".join(capsys.readouterr())
    assert cli.main(["memory", "forget", "--runs", "--yes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["runs"] == 2
    with pytest.raises(RunNotFoundError):
        store.load("broken", LOCAL)
    assert list((tmp_path / "runs").rglob("*.*")) == []
