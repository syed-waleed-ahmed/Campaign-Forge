"""The log of a campaign: what happened, when and by whom (ADR-049).

An entry is written in the transaction of the change it tells about, so there is no change
without its entry and no entry without its change. A trigger refuses to alter one. Only
deleting everything of a user removes entries, and a run that could not start takes its own
entry with it.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from ..domain.activity import Activity, ActivityEntry, ActivityKind
from ..domain.scope import Scope
from .database import Database, now
from .scoped import check_campaign, owner

#: The brief is saved while a person types. Within this time it is one change.
SAME_CHANGE = timedelta(minutes=10)


def log(
    conn: sqlite3.Connection,
    database: Database,
    scope: Scope,
    campaign_id: str,
    entry: ActivityEntry,
) -> None:
    """Add an entry in the caller's transaction, with the name of the member who did it."""
    if entry.by == "person":
        entry = entry.model_copy(update={"person": scope.person})
    if entry.kind is ActivityKind.BRIEF_CHANGED:
        fields = tuple(f for f in entry.fields if f not in _just_changed(conn, scope, campaign_id))
        if not fields:
            return
        entry = entry.model_copy(update={"fields": fields})
    data = entry.model_dump(mode="json", exclude={"kind"}, exclude_defaults=True)
    conn.execute(
        "INSERT INTO activity (org_id, user_id, campaign_id, kind, run_id, entry_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            *owner(scope),
            campaign_id,
            entry.kind.value,
            entry.run_id,
            json.dumps(database.clean(data)),
            now(),
        ),
    )


def _just_changed(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> set[str]:
    """The fields that the last entries of the same person, if they are recent, already name as
    changed."""
    since = datetime.fromisoformat(now()) - SAME_CHANGE
    fields: set[str] = set()
    for row in conn.execute(
        "SELECT kind, entry_json, created_at FROM activity "
        "WHERE org_id = ? AND user_id = ? AND campaign_id = ? ORDER BY id DESC LIMIT 20",
        (*owner(scope), campaign_id),
    ):
        recent = datetime.fromisoformat(row["created_at"]) >= since
        entry = json.loads(row["entry_json"])
        same = row["kind"] == ActivityKind.BRIEF_CHANGED.value and (
            entry.get("person") == scope.person
        )
        if not (same and recent):
            break
        fields.update(entry.get("fields", ()))
    return fields


def last_editor(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> str | None:
    """The member who made the last change that gave the campaign a new revision."""
    row = conn.execute(
        "SELECT entry_json FROM activity WHERE org_id = ? AND user_id = ? AND campaign_id = ? "
        "AND kind IN (?, ?) ORDER BY id DESC LIMIT 1",
        (
            *owner(scope),
            campaign_id,
            ActivityKind.BRIEF_CHANGED.value,
            ActivityKind.STATUS_CHANGED.value,
        ),
    ).fetchone()
    return json.loads(row["entry_json"]).get("person") if row else None


def forget_run(conn: sqlite3.Connection, scope: Scope, run_id: str) -> None:
    """Remove the entry of a run that could not start: it did not happen."""
    conn.execute(
        "DELETE FROM activity WHERE org_id = ? AND user_id = ? AND run_id = ?",
        (*owner(scope), run_id),
    )


class ActivityStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def page(
        self, scope: Scope, campaign_id: str, *, limit: int, before: int | None = None
    ) -> tuple[list[Activity], int | None]:
        """Entries, newest first, and the ``before`` of the next page (``None``: the end)."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM activity WHERE org_id = ? AND user_id = ? AND campaign_id = ? "
                f"{'AND id < ? ' if before is not None else ''}ORDER BY id DESC LIMIT ?",
                (*owner(scope), campaign_id, *(() if before is None else (before,)), limit + 1),
            ).fetchall()
        entries = [_activity(row) for row in rows[:limit]]
        return entries, entries[-1].id if len(rows) > limit else None

    def last(self, scope: Scope, campaign_id: str, kind: ActivityKind) -> Activity | None:
        """The newest entry of one kind."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            row = conn.execute(
                "SELECT * FROM activity WHERE org_id = ? AND user_id = ? AND campaign_id = ? "
                "AND kind = ? ORDER BY id DESC LIMIT 1",
                (*owner(scope), campaign_id, kind.value),
            ).fetchone()
        return None if row is None else _activity(row)


def _activity(row: sqlite3.Row) -> Activity:
    return Activity(
        id=row["id"], kind=row["kind"], at=row["created_at"], **json.loads(row["entry_json"])
    )
