"""Copies of the database that leave the computer: what a backup holds, and its checks."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable
from pathlib import Path

from ..domain.delivery import DeliveryStatus, Destination
from ..exceptions import StorageError
from ..memory import sqlite as memory_sqlite
from .database import DATA_TABLES, applied_to, database_errors, has_table
from .migrations import MIGRATIONS

#: Who is signed in is nothing to keep: a restored session could be one that was ended.
_LEFT_OUT = ("browser_sessions",)
#: Passwords and links stay on this computer. Members keep their role, and need a new link.
_FORGET_PASSWORDS = "UPDATE members SET password_hash = NULL, link_hash = NULL"


def snapshot(source: Path, target: Path, clean: Callable[[str], str]) -> None:
    """Copy the database as it is at one moment, while other programs go on using it.

    ``clean`` gets every stored text, and what it returns goes into the copy. The copy has no
    browser sessions and no passwords, and it is written without the space of deleted rows,
    which still has their text.
    """
    with (
        database_errors(),
        contextlib.closing(memory_sqlite.connect(source)) as live,
        contextlib.closing(sqlite3.connect(target, isolation_level=None)) as copy,
    ):
        live.backup(copy)  # all pages in one step, so in one read transaction
        copy.execute("PRAGMA journal_mode = DELETE")  # one file, without a -wal beside it
        copy.execute("BEGIN")
        for table in _LEFT_OUT:
            if has_table(copy, table):
                copy.execute(f"DELETE FROM {table}")
        if has_table(copy, "members"):
            copy.execute(_FORGET_PASSWORDS)
        _keep_nothing_waiting(copy)
        _clean_texts(copy, clean)
        copy.execute("COMMIT")
        copy.execute("VACUUM")


def _keep_nothing_waiting(copy: sqlite3.Connection) -> None:
    """What waits for Buffer or Brevo now is sent by the program that is running. A restored
    copy would send it a second time, and they could not tell."""
    if 9 not in applied_to(copy):
        return
    for destination in (Destination.BUFFER, Destination.BREVO):
        copy.execute(
            "UPDATE webhook_deliveries SET status = ?, error = ?, sending = 0, "
            "next_attempt_at = NULL WHERE status = ? AND destination = ?",
            (
                DeliveryStatus.UNKNOWN.value,
                destination.in_doubt,
                DeliveryStatus.WAITING.value,
                destination.value,
            ),
        )


def _clean_texts(copy: sqlite3.Connection, clean: Callable[[str], str]) -> None:
    copy.create_function(
        "clean", 1, lambda value: clean(value) if isinstance(value, str) else value
    )
    # A version of a text cannot be changed. In the copy it has to be possible.
    triggers = copy.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
    for name, _ in triggers:
        copy.execute(f'DROP TRIGGER "{name}"')
    tables = copy.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
        "AND name NOT LIKE 'documents_fts%'"  # the search index is made from "documents"
    ).fetchall()
    for (table,) in tables:
        for _, column, kind, *_ in copy.execute(f'PRAGMA table_info("{table}")').fetchall():
            if kind.upper() == "TEXT":
                changed = copy.execute(
                    f'UPDATE "{table}" SET "{column}" = clean("{column}") '
                    f'WHERE "{column}" <> clean("{column}")'
                ).rowcount
                if changed and table == "documents":
                    # The search index has the words too. The program makes a new one.
                    copy.execute("DROP TABLE IF EXISTS documents_fts")
                    copy.execute("INSERT OR REPLACE INTO memory_meta VALUES ('fts_stale', '1')")
    for _, sql in triggers:
        copy.execute(sql)


def check_snapshot(path: Path) -> None:
    """Whether this version can use a copy. One from an older version is upgraded when it is
    opened.

    Raises:
        StorageError: if it is damaged, no database of Campaign Forge, or from a newer version.
    """
    with database_errors(), contextlib.closing(sqlite3.connect(path)) as copy:
        (result,) = copy.execute("PRAGMA integrity_check(1)").fetchone()
        if result != "ok":
            raise StorageError(f"The database in it is damaged: {result}.")
        unknown = applied_to(copy) - {migration.number for migration in MIGRATIONS}
        if not any(has_table(copy, table) for table in DATA_TABLES):
            raise StorageError("It holds no database of Campaign Forge.")
        memory = 0
        if has_table(copy, "memory_meta"):
            found = copy.execute("SELECT value FROM memory_meta WHERE key = 'schema_version'")
            memory = int((found.fetchone() or (0,))[0])
    if unknown or memory > memory_sqlite.SCHEMA_VERSION:
        raise StorageError("A newer version of Campaign Forge wrote it. Upgrade to use it.")


def is_open(path: Path) -> bool:
    """Whether another connection uses the database now, such as that of a running server.

    A file that is no database counts as not open. Asking also moves everything that is in the
    write-ahead log into the file, so that the file alone is complete.
    """
    with contextlib.closing(sqlite3.connect(path, timeout=0)) as conn:
        try:
            # Leaving the write-ahead log is possible only for the last connection.
            conn.execute("PRAGMA journal_mode = DELETE")
        except sqlite3.Error as exc:
            return exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
    return False


def holds_data(path: Path) -> bool:
    """Whether the file has something to lose. One that cannot be read may have."""
    try:
        with contextlib.closing(sqlite3.connect(path)) as conn:
            return any(
                has_table(conn, table)
                and conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None
                for table in DATA_TABLES
            )
    except sqlite3.Error:
        return True
