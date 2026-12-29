"""Opens the campaign database and brings its tables up to date.

* **One transaction.** All missing migrations are applied together. If one fails, none of
  them stays, and the file works with the version that wrote it.
* **Backup first.** A file that already holds data is copied before it is changed, next to
  the original: ``campaign_forge.db.v0-20261229T101500.bak``. The number is the state the
  copy has. Backups are never deleted by the application.
* **One writer.** The transaction takes the write lock before it looks at the state, so of
  two processes that start together one migrates and the other finds the work done.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..exceptions import StorageError
from ..logging_config import get_logger
from ..memory import sqlite as memory_sqlite
from ..security.redaction import redact
from .listing import add_functions
from .migrations import MIGRATIONS, Migration

#: Tables that hold user data written by earlier versions, or by this package.
_DATA_TABLES = ("brands", "documents", "runs", "campaigns", "audiences")

_log = get_logger("storage")
_last_moment = datetime.min.replace(tzinfo=timezone.utc)
_moment_lock = threading.Lock()


class Database:
    """One connection to the campaign database, guarded by a lock.

    Args:
        path: A database file, or ``":memory:"``.
        secrets: Configured secret values. :meth:`clean` removes them, and key-shaped
            strings, from everything that is stored.
        migrations: Only tests pass their own.

    Raises:
        StorageError: if the file cannot be opened or upgraded, or a newer version wrote it.
    """

    def __init__(
        self,
        path: Path | str = memory_sqlite.IN_MEMORY,
        *,
        secrets: Iterable[str] = (),
        migrations: tuple[Migration, ...] = MIGRATIONS,
    ) -> None:
        self.path = str(path)
        self._secrets = tuple(secrets)
        self._lock = threading.Lock()
        with _database_errors():
            self._conn = _connect(path)
        try:
            with _database_errors():
                self._migrate(migrations)
        except BaseException:
            self._conn.close()  # never leave a connection open behind a failed constructor
            raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """A transaction that has the write lock from the start, so what it reads stays true."""
        with self._lock, _database_errors():
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        with self._lock, _database_errors():
            yield self._conn

    def clean(self, value: Any) -> Any:
        """``value`` with secrets removed from every string in it."""
        if isinstance(value, str):
            return redact(value, self._secrets)
        if isinstance(value, (list, tuple)):
            return [self.clean(item) for item in value]
        if isinstance(value, dict):
            return {key: self.clean(item) for key, item in value.items()}
        return value

    # ------------------------------------------------------------------ #
    # Migrations
    # ------------------------------------------------------------------ #
    def _migrate(self, migrations: tuple[Migration, ...]) -> None:
        known = {migration.number for migration in migrations}
        if self._applied() == known:  # the usual case needs no write lock
            return
        backup: Path | None = None
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            applied = self._applied()  # another process may have migrated in the meantime
            if applied - known:
                raise StorageError(
                    f"The campaign database {self.path} has format {max(applied)}; this version "
                    f"supports {max(known)}. Upgrade Campaign Forge to open it."
                )
            if applied != known and self._holds_data():
                backup = self._back_up(max(applied, default=0))
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS storage_migrations "
                "(number INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
            )
            # By number and not from the last one on: two changes that were made at the same
            # time can reach a file in either order.
            for migration in migrations:
                if migration.number in applied:
                    continue
                for statement in migration.statements:
                    self._conn.execute(statement)
                self._conn.execute(
                    "INSERT INTO storage_migrations (number, name, applied_at) VALUES (?, ?, ?)",
                    (migration.number, migration.name, now()),
                )
            self._conn.commit()
        except BaseException:
            self._conn.rollback()
            if backup is not None:  # the file is as it was, so its copy is of no use
                backup.unlink(missing_ok=True)
            raise
        if backup is not None:
            _log.info("Upgraded %s to format %d; backup: %s", self.path, max(known), backup.name)

    def _applied(self) -> set[int]:
        """The numbers of the migrations this file has."""
        if not self._has_table("storage_migrations"):
            return set()
        return {int(n) for (n,) in self._conn.execute("SELECT number FROM storage_migrations")}

    def _has_table(self, name: str) -> bool:
        found = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        return found is not None

    def _holds_data(self) -> bool:
        return self.path != memory_sqlite.IN_MEMORY and any(
            self._has_table(table)
            and self._conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None
            for table in _DATA_TABLES
        )

    def _back_up(self, state: int) -> Path:
        """Copy the file as it is. This connection holds the write lock, so it is still."""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        target = Path(f"{self.path}.v{state}-{stamp}.bak")
        # A name of its own until it is complete: a half-written copy must not look like one.
        partial = target.with_name(target.name + ".part")
        try:
            with (
                contextlib.closing(_connect(self.path)) as source,
                contextlib.closing(sqlite3.connect(partial)) as copy,
            ):
                source.backup(copy)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        os.replace(partial, target)
        return target


def _connect(path: Path | str) -> sqlite3.Connection:
    """The only way to open the file here: some queries need functions that SQLite lacks."""
    conn = memory_sqlite.connect(path)
    add_functions(conn)
    return conn


@contextmanager
def _database_errors() -> Iterator[None]:
    """A locked, full or damaged database, as the package's own error."""
    try:
        yield
    except (sqlite3.Error, OSError) as exc:
        raise StorageError(f"The campaign database cannot be used: {exc}.") from exc


def now() -> str:
    """The time, and always later than the call before: some clocks stand still for 15 ms.

    The order of two changes is read from their times, so they must not be the same.
    """
    global _last_moment
    with _moment_lock:
        moment = datetime.now(timezone.utc)
        _last_moment = max(moment, _last_moment + timedelta(microseconds=1))
        return _last_moment.isoformat(timespec="microseconds")
