"""The fact sheets of campaigns (ADR-048)."""

from __future__ import annotations

import json
import sqlite3
import uuid

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.facts import Fact, FactDraft
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConflictError, NotFoundError
from .activity import log
from .database import Database, now
from .scoped import check_campaign, owner, touch

MAX_FACTS_PER_CAMPAIGN = 200
#: How many earlier values of a fact are looked for in the texts.
MAX_FORMER_VALUES = 20


class FactStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self, scope: Scope, campaign_id: str) -> list[Fact]:
        """The facts of a campaign in the order they were added."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM facts WHERE campaign_id = ? AND org_id = ? AND user_id = ? "
                "ORDER BY created_at, rowid",
                (campaign_id, *owner(scope)),
            ).fetchall()
        return [_fact(row) for row in rows]

    def get(self, scope: Scope, campaign_id: str, fact_id: str) -> Fact:
        with self._database.read() as conn:
            return self._get(conn, scope, campaign_id, fact_id)

    def add(
        self, scope: Scope, campaign_id: str, draft: FactDraft, *, replaces: str | None = None
    ) -> Fact:
        """Add a fact. ``replaces`` is a value that the texts may still have."""
        draft = self._clean(draft)
        fact_id = _new_id()
        moment = now()
        former = [] if replaces in (None, draft.value) else [self._database.clean(replaces)]
        with self._database.write() as conn:
            check_campaign(conn, scope, campaign_id)
            (count,) = conn.execute(
                "SELECT count(*) FROM facts WHERE campaign_id = ? AND org_id = ? AND user_id = ?",
                (campaign_id, *owner(scope)),
            ).fetchone()
            if count >= MAX_FACTS_PER_CAMPAIGN:
                raise CapacityError(f"This campaign already has {count} facts, which is the limit.")
            conn.execute(
                "INSERT INTO facts (id, org_id, user_id, campaign_id, label, kind, value, source, "
                "former_json, revision, created_at, updated_at, changed_by) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    fact_id,
                    *owner(scope),
                    campaign_id,
                    draft.label,
                    draft.kind.value,
                    draft.value,
                    draft.source,
                    json.dumps(former),
                    moment,
                    moment,
                    scope.person,
                ),
            )
            self._log(
                conn,
                scope,
                campaign_id,
                ActivityKind.FACT_ADDED,
                draft.label,
                before=former[0] if former else None,
                after=draft.value,
            )
            return self._get(conn, scope, campaign_id, fact_id)

    def update(
        self, scope: Scope, campaign_id: str, fact_id: str, draft: FactDraft, *, revision: int
    ) -> Fact:
        """Replace a fact. A value it had before is kept, so that texts can be corrected.

        Raises:
            ConflictError: if ``revision`` is not the current one.
        """
        draft = self._clean(draft)
        with self._database.write() as conn:
            old = self._get(conn, scope, campaign_id, fact_id)
            _check_revision(old, revision)
            if all(getattr(old, name) == value for name, value in draft):
                return old
            former = old.former
            if draft.kind is not old.kind:
                former = ()  # values of another kind are no older values of this one
            elif draft.value != old.value:
                former = (old.value, *(v for v in former if v not in (old.value, draft.value)))
            conn.execute(
                "UPDATE facts SET label = ?, kind = ?, value = ?, source = ?, former_json = ?, "
                "revision = revision + 1, updated_at = ?, changed_by = ? "
                "WHERE id = ? AND org_id = ? AND user_id = ?",
                (
                    draft.label,
                    draft.kind.value,
                    draft.value,
                    draft.source,
                    json.dumps(former[:MAX_FORMER_VALUES]),
                    now(),
                    scope.person,
                    fact_id,
                    *owner(scope),
                ),
            )
            self._log(
                conn,
                scope,
                campaign_id,
                ActivityKind.FACT_CHANGED,
                draft.label,
                before=old.value,
                after=draft.value,
            )
            return self._get(conn, scope, campaign_id, fact_id)

    def remove(self, scope: Scope, campaign_id: str, fact_id: str, *, revision: int) -> None:
        """
        Raises:
            ConflictError: if ``revision`` is not the current one.
        """
        with self._database.write() as conn:
            fact = self._get(conn, scope, campaign_id, fact_id)
            _check_revision(fact, revision)
            conn.execute(
                "DELETE FROM facts WHERE id = ? AND org_id = ? AND user_id = ?",
                (fact_id, *owner(scope)),
            )
            self._log(
                conn,
                scope,
                campaign_id,
                ActivityKind.FACT_REMOVED,
                fact.label,
                before=fact.value,
            )

    @staticmethod
    def _get(conn: sqlite3.Connection, scope: Scope, campaign_id: str, fact_id: str) -> Fact:
        row = conn.execute(
            "SELECT * FROM facts WHERE id = ? AND campaign_id = ? AND org_id = ? AND user_id = ?",
            (fact_id, campaign_id, *owner(scope)),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Fact {fact_id!r} not found.")
        return _fact(row)

    def _clean(self, draft: FactDraft) -> FactDraft:
        # Without a second validation: "[REDACTED]" can be longer than the secret.
        return FactDraft.model_construct(
            label=self._database.clean(draft.label),
            kind=draft.kind,
            value=self._database.clean(draft.value),
            source=self._database.clean(draft.source),
        )

    def _log(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        kind: ActivityKind,
        label: str,
        *,
        before: str | None = None,
        after: str | None = None,
    ) -> None:
        entry = ActivityEntry(kind=kind, fact=label, before=before, after=after)
        log(conn, self._database, scope, campaign_id, entry)
        touch(conn, scope, campaign_id, now())


def _check_revision(fact: Fact, revision: int) -> None:
    if fact.revision != revision:
        by = f" by {fact.changed_by}" if fact.changed_by else ""
        raise ConflictError(
            f"The fact {fact.label!r} was changed{by} after you opened it. It is now "
            f"{fact.value!r}. Your change was not saved."
        )


def _fact(row: sqlite3.Row) -> Fact:
    return Fact(
        id=row["id"],
        campaign_id=row["campaign_id"],
        label=row["label"],
        kind=row["kind"],
        value=row["value"],
        source=row["source"],
        former=tuple(json.loads(row["former_json"])),
        revision=row["revision"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        changed_by=row["changed_by"],
    )


def copy_facts(conn: sqlite3.Connection, scope: Scope, campaign_id: str, copy_id: str) -> None:
    """Give the copy of a campaign the same facts, each as a new one."""
    moment = now()
    for row in conn.execute(
        "SELECT * FROM facts WHERE campaign_id = ? AND org_id = ? AND user_id = ? "
        "ORDER BY created_at, rowid",
        (campaign_id, *owner(scope)),
    ).fetchall():
        fresh = {
            "id": _new_id(),
            "campaign_id": copy_id,
            "revision": 1,
            "created_at": moment,
            "updated_at": moment,
            "changed_by": scope.person,
        }
        values = {**dict(row), **fresh}
        conn.execute(
            f"INSERT INTO facts ({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})",
            tuple(values.values()),
        )


def _new_id() -> str:
    return f"fct-{uuid.uuid4().hex[:12]}"
