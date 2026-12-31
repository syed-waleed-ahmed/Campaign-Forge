"""Run stores: where run records and checkpoints live.

Every operation takes a :class:`~campaign_forge.domain.scope.Scope`, so one
tenant can never read another tenant's runs.

* :class:`InMemoryRunStore`: tests, the v1 facade, and engines whose runs nobody
  reads later (offline benchmarks, the count of the calls of a plan).
* :class:`JsonFileRunStore`: zero-dependency local persistence for the CLI.
  Writes are atomic (write to a temporary file, then ``os.replace``), and path
  components are encoded so ids cannot escape the root directory.
* :class:`SqliteRunStore`: one SQLite file (stdlib ``sqlite3``) that can be shared
  with the memory store (``CF_RUN_STORE=sqlite``). It passes the same contract
  tests as the other stores.

A list of runs shows a :class:`~campaign_forge.orchestration.state.RunSummary` of each.
Reading every record for that would take seconds, so the stores keep the summaries
beside the records. One record that cannot be read never hides the others: the list
names it (:attr:`RunPage.unreadable`).

A Postgres store is deferred until it can be tested against a real database
(ADR-031).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol, TypeVar

from ..domain.scope import Scope
from ..exceptions import RunNotFoundError, RunStoreError
from ..logging_config import get_logger
from ..memory.sqlite import IN_MEMORY, connect, erase
from .state import RUN_ID_PATTERN, RunRecord, RunSummary

T = TypeVar("T")

_log = get_logger("runs")
_RUN_ID_RE = re.compile(RUN_ID_PATTERN)
_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]")


@dataclass(frozen=True)
class RunPage:
    """Runs of one scope, newest first.

    Attributes:
        total: How many runs the scope has, on this page or not.
        unreadable: Ids of stored runs met on the way that cannot be read. They count
            in ``total``.
    """

    runs: list[RunSummary]
    total: int
    unreadable: tuple[str, ...] = ()


class RunStore(Protocol):
    def save(self, record: RunRecord) -> None: ...

    def load(self, run_id: str, scope: Scope) -> RunRecord:
        """The run. ``RunNotFoundError`` if unknown, ``RunStoreError`` if it is damaged."""
        ...

    def list_summaries(
        self, scope: Scope, *, limit: int | None = None, offset: int = 0
    ) -> RunPage: ...

    def list_runs(self, scope: Scope) -> list[RunRecord]:
        """Every record that can be read, newest first. Slow: prefer the summaries."""
        ...

    def delete(self, run_id: str, scope: Scope) -> None: ...


def _check_run_id(run_id: str) -> None:
    if not _RUN_ID_RE.fullmatch(run_id):
        raise RunNotFoundError(f"Invalid run id {run_id!r}.")


def _parse(run_id: str, raw: str) -> RunRecord:
    try:
        return RunRecord.model_validate_json(raw)
    except ValueError:  # the details would repeat the record's content
        raise RunStoreError(
            f"Run {run_id!r} is stored, but cannot be read. It may be damaged, or written by "
            "a newer version."
        ) from None


@lru_cache(maxsize=256)
def _warn(message: str) -> None:
    """Log a run that a list leaves out: once, although a page asks for the list often."""
    _log.warning("left out of the list of runs: %s", message)


def _page(
    summaries: Iterable[RunSummary], unreadable: Iterable[str], limit: int | None, offset: int
) -> RunPage:
    runs = sorted(summaries, key=lambda r: (r.created_at, r.run_id), reverse=True)
    damaged = tuple(sorted(unreadable))
    end = None if limit is None else offset + limit
    return RunPage(runs[offset:end], len(runs) + len(damaged), damaged)


def _readable(store: RunStore, scope: Scope) -> list[RunRecord]:
    records = []
    for summary in store.list_summaries(scope).runs:
        with suppress(RunNotFoundError, RunStoreError):  # deleted or damaged since
            records.append(store.load(summary.run_id, scope))
    return records


class InMemoryRunStore:
    """Thread-safe in-process store. Records are kept as JSON, so callers never share objects."""

    def __init__(self) -> None:
        self._data: dict[tuple[Scope, str], tuple[str, RunSummary]] = {}
        self._lock = threading.Lock()

    def save(self, record: RunRecord) -> None:
        with self._lock:
            self._data[(record.scope, record.run_id)] = (
                record.model_dump_json(),
                record.overview(),
            )

    def load(self, run_id: str, scope: Scope) -> RunRecord:
        with self._lock:
            stored = self._data.get((scope, run_id))
        if stored is None:
            raise RunNotFoundError(f"Run {run_id!r} not found.")
        return _parse(run_id, stored[0])

    def list_summaries(self, scope: Scope, *, limit: int | None = None, offset: int = 0) -> RunPage:
        with self._lock:
            summaries = [summary for (s, _), (_, summary) in self._data.items() if s == scope]
        return _page(summaries, (), limit, offset)

    def list_runs(self, scope: Scope) -> list[RunRecord]:
        return _readable(self, scope)

    def delete(self, run_id: str, scope: Scope) -> None:
        with self._lock:
            if self._data.pop((scope, run_id), None) is None:
                raise RunNotFoundError(f"Run {run_id!r} not found.")


#: Attempts to read or replace a checkpoint file.
REPLACE_ATTEMPTS = 8


def _patiently(action: Callable[[], T], *, sleep: Callable[[float], None] = time.sleep) -> T:
    """Do ``action`` and wait out a brief lock on Windows.

    A file cannot be replaced while a reader or a virus scanner has it open, nor read in the
    moment it is replaced. Both raise ``PermissionError`` and work shortly after.
    """
    for attempt in range(REPLACE_ATTEMPTS - 1):
        try:
            return action()
        except PermissionError:
            sleep(0.05 * (attempt + 1))
    return action()


def replace_file(source: str, target: Path, *, sleep: Callable[[float], None] = time.sleep) -> None:
    """Put ``source`` in the place of ``target``, also if something reads it at the moment."""
    _patiently(lambda: os.replace(source, target), sleep=sleep)


def _safe_component(value: str) -> str:
    """A filesystem-safe, collision-resistant directory name for a scope id."""
    slug = _UNSAFE_RE.sub("_", value)[:40] or "_"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{digest}"


#: The summaries of a scope's runs, beside its JSON files. Only a cache: each entry names
#: the file it was made from, so it is never trusted after the run changed. The name does
#: not end in ``.json``, because earlier versions read every such file as a run.
SUMMARY_CACHE = "summaries.cache"
#: Raise it when :class:`RunSummary` changes; older caches are then ignored.
_CACHE_VERSION = 1


def _stamp(path: Path) -> list[int]:
    """What tells one version of a file from the next (every save makes a new file)."""
    stat = path.stat()
    return [stat.st_ino, stat.st_size, stat.st_mtime_ns]


class JsonFileRunStore:
    """One JSON file per run under ``root/<org>/<user>/<run_id>.json``."""

    def __init__(self, root: Path | str) -> None:
        self._root = Path(root)
        self._lock = threading.Lock()

    def _inside(self, *names: str) -> Path:
        """A path below the root. The names are safe already; this holds if that ever changes."""
        root = os.path.join(os.path.abspath(self._root), "")
        path = os.path.abspath(os.path.join(root, *names))
        if not path.startswith(root):
            raise RunNotFoundError("This run is outside of the folder of the runs.")
        return Path(path)

    def _dir(self, scope: Scope) -> Path:
        return self._inside(_safe_component(scope.org_id), _safe_component(scope.user_id))

    def _path(self, run_id: str, scope: Scope) -> Path:
        _check_run_id(run_id)
        org, user = _safe_component(scope.org_id), _safe_component(scope.user_id)
        return self._inside(org, user, f"{run_id}.json")

    def save(self, record: RunRecord) -> None:
        path = self._path(record.run_id, record.scope)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write(path, record.model_dump_json(indent=2))

    def _write(self, path: Path, payload: str) -> None:
        with self._lock:
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                replace_file(tmp, path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise

    def load(self, run_id: str, scope: Scope) -> RunRecord:
        path = self._path(run_id, scope)
        try:
            raw = _patiently(lambda: path.read_text(encoding="utf-8", errors="replace"))
        except FileNotFoundError:
            raise RunNotFoundError(f"Run {run_id!r} not found.") from None
        return _parse(run_id, raw)

    def list_summaries(self, scope: Scope, *, limit: int | None = None, offset: int = 0) -> RunPage:
        directory = self._dir(scope)
        cached = self._read_cache(directory)
        entries: dict[str, Any] = {}
        summaries, unreadable = [], []
        for path in directory.glob("*.json"):
            run_id = path.stem
            if not _RUN_ID_RE.fullmatch(run_id):  # a temporary file, or not one of ours
                continue
            try:
                stamp = _stamp(path)  # before reading: a save in between makes it outdated
                entry = cached.get(run_id)
                if entry is not None and entry["stamp"] == stamp:
                    summary = RunSummary.model_validate(entry["summary"])
                else:
                    summary = self.load(run_id, scope).overview()
            except (RunNotFoundError, FileNotFoundError):  # deleted meanwhile
                continue
            except (RunStoreError, OSError) as exc:
                _warn(str(exc))
                unreadable.append(run_id)
                continue
            entries[run_id] = {"stamp": stamp, "summary": summary.model_dump(mode="json")}
            summaries.append(summary)
        if entries != cached:
            self._write_cache(directory, entries)
        return _page(summaries, unreadable, limit, offset)

    @staticmethod
    def _read_cache(directory: Path) -> dict[str, Any]:
        try:
            cache = json.loads((directory / SUMMARY_CACHE).read_text(encoding="utf-8"))
            if cache["version"] == _CACHE_VERSION:
                return dict(cache["runs"])
        except (OSError, ValueError, KeyError, TypeError):
            pass  # none yet, or not usable: the records have everything
        return {}

    def _write_cache(self, directory: Path, entries: dict[str, Any]) -> None:
        path = directory / SUMMARY_CACHE
        with suppress(OSError):  # a read-only folder only makes the next list slower
            if entries:
                self._write(path, json.dumps({"version": _CACHE_VERSION, "runs": entries}))
            else:
                path.unlink(missing_ok=True)

    def list_runs(self, scope: Scope) -> list[RunRecord]:
        return _readable(self, scope)

    def files(self) -> Iterator[tuple[str, bytes]]:
        """The runs of every scope, for a backup: the path below the root, and the content."""
        for path in sorted(self._root.glob("*/*/*.json")):
            if _RUN_ID_RE.fullmatch(path.stem):
                with suppress(FileNotFoundError):  # deleted meanwhile
                    yield path.relative_to(self._root).as_posix(), _patiently(path.read_bytes)

    def delete(self, run_id: str, scope: Scope) -> None:
        path = self._path(run_id, scope)
        try:
            path.unlink()
        except FileNotFoundError:
            raise RunNotFoundError(f"Run {run_id!r} not found.") from None
        cached = self._read_cache(path.parent)
        if cached.pop(run_id, None) is not None:
            self._write_cache(path.parent, cached)


class SqliteRunStore:
    """One row per run in a ``runs`` table, keyed by scope and run id.

    Each operation opens and closes its own connection. Nothing is held open
    between calls, so an engine built for one CLI command never leaks a
    connection. Run writes are infrequent, so the cost is negligible.

    A row written by version 2.1.7 or earlier has no summary; the first list adds it.
    """

    def __init__(self, path: Path | str) -> None:
        if str(path) == IN_MEMORY:
            raise ValueError("SqliteRunStore needs a file; use InMemoryRunStore instead.")
        self._path = Path(path)
        self._lock = threading.Lock()
        with self._connection() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS runs ("
                "org_id TEXT NOT NULL, user_id TEXT NOT NULL, run_id TEXT NOT NULL, "
                "created_at TEXT NOT NULL, record_json TEXT NOT NULL, summary_json TEXT, "
                "PRIMARY KEY (org_id, user_id, run_id))"
            )
            if not self._has_summaries(conn):
                conn.execute("BEGIN IMMEDIATE")  # of two processes, the second one waits
                if not self._has_summaries(conn):
                    conn.execute("ALTER TABLE runs ADD COLUMN summary_json TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS runs_by_age ON runs (org_id, user_id, created_at)"
            )

    @staticmethod
    def _has_summaries(conn: sqlite3.Connection) -> bool:
        columns = conn.execute("PRAGMA table_info(runs)").fetchall()
        return any(column["name"] == "summary_json" for column in columns)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """A connection that commits on success, rolls back on error, and is always closed."""
        with self._lock:
            conn = connect(self._path)
            try:
                with conn:
                    yield conn
            finally:
                conn.close()

    def save(self, record: RunRecord) -> None:
        _check_run_id(record.run_id)
        with self._connection() as conn:
            conn.execute(
                "INSERT INTO runs (org_id, user_id, run_id, created_at, record_json, "
                "summary_json) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (org_id, user_id, run_id) DO UPDATE SET "
                "record_json = excluded.record_json, summary_json = excluded.summary_json",
                (
                    record.scope.org_id,
                    record.scope.user_id,
                    record.run_id,
                    record.created_at.isoformat(),
                    record.model_dump_json(),
                    record.overview().model_dump_json(),
                ),
            )

    def load(self, run_id: str, scope: Scope) -> RunRecord:
        _check_run_id(run_id)
        with self._connection() as conn:
            row = conn.execute(
                "SELECT record_json FROM runs WHERE org_id = ? AND user_id = ? AND run_id = ?",
                (scope.org_id, scope.user_id, run_id),
            ).fetchone()
        if row is None:
            raise RunNotFoundError(f"Run {run_id!r} not found.")
        return _parse(run_id, row["record_json"])

    def list_summaries(self, scope: Scope, *, limit: int | None = None, offset: int = 0) -> RunPage:
        owner = (scope.org_id, scope.user_id)
        summaries, unreadable = [], []
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT run_id, summary_json, "
                "CASE WHEN summary_json IS NULL THEN record_json END AS record_json "
                "FROM runs WHERE org_id = ? AND user_id = ? "
                "ORDER BY created_at DESC, run_id DESC LIMIT ? OFFSET ?",
                (*owner, -1 if limit is None else limit, offset),
            ).fetchall()
            (total,) = conn.execute(
                "SELECT count(*) FROM runs WHERE org_id = ? AND user_id = ?", owner
            ).fetchone()
            for row in rows:
                run_id = row["run_id"]
                if row["summary_json"] is not None:
                    summaries.append(RunSummary.model_validate_json(row["summary_json"]))
                    continue
                try:
                    summary = _parse(run_id, row["record_json"]).overview()
                except RunStoreError as exc:
                    _warn(str(exc))
                    unreadable.append(run_id)
                    continue
                summaries.append(summary)
                conn.execute(
                    "UPDATE runs SET summary_json = ? "
                    "WHERE org_id = ? AND user_id = ? AND run_id = ? AND summary_json IS NULL",
                    (summary.model_dump_json(), *owner, run_id),
                )
        return RunPage(summaries, total, tuple(unreadable))

    def list_runs(self, scope: Scope) -> list[RunRecord]:
        return _readable(self, scope)

    def delete(self, run_id: str, scope: Scope) -> None:
        _check_run_id(run_id)
        with self._connection() as conn:
            deleted = conn.execute(
                "DELETE FROM runs WHERE org_id = ? AND user_id = ? AND run_id = ?",
                (scope.org_id, scope.user_id, run_id),
            ).rowcount
            conn.commit()
            erase(conn)
        if not deleted:
            raise RunNotFoundError(f"Run {run_id!r} not found.")
