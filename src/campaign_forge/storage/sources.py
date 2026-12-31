"""The sources of campaigns (ADR-071).

A run reads them, so a change counts as one of the campaign: it raises the revision of the
campaign, and a plan that a person has read before is not started any more. The digest of what
the sources say is a column of the campaign, written in the same transaction.
"""

from __future__ import annotations

import sqlite3
import uuid

from pydantic import ValidationError

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.campaign_sources import CampaignSource, SourceDraft, digest_of, twin_of
from ..domain.scope import Scope
from ..domain.sources import MAX_SOURCES
from ..exceptions import CapacityError, ConfigurationError, ConflictError, NotFoundError
from .activity import log
from .database import Database, now
from .scoped import check_campaign, owner


class SourceStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self, scope: Scope, campaign_id: str) -> list[CampaignSource]:
        """The sources of a campaign in the order they were added."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            return _sources(conn, scope, campaign_id)

    def add(self, scope: Scope, campaign_id: str, draft: SourceDraft) -> CampaignSource:
        """
        Raises:
            CapacityError: if the campaign has as many sources as a run can read.
            ConfigurationError: if a field has a key in it and is too long without it.
            ConflictError: if the campaign has the same text from the same place already.
        """
        source_id, moment = _new_id(), now()
        with self._database.write() as conn:
            check_campaign(conn, scope, campaign_id)
            others = _sources(conn, scope, campaign_id)
            if len(others) >= MAX_SOURCES:
                raise CapacityError(
                    f"This campaign already has {len(others)} sources, which is the limit. "
                    "Remove one first."
                )
            values = self._values(draft)
            _check_twin(values, others)
            conn.execute(
                "INSERT INTO campaign_sources (id, org_id, user_id, campaign_id, title, content, "
                "url, dated, revision, created_at, updated_at, changed_by) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (source_id, *owner(scope), campaign_id, *values, moment, moment, scope.person),
            )
            self._changed(conn, scope, campaign_id, ActivityKind.SOURCE_ADDED, values[0])
            return _source(conn, scope, campaign_id, source_id)

    def update(
        self, scope: Scope, campaign_id: str, source_id: str, draft: SourceDraft, *, revision: int
    ) -> CampaignSource:
        """Replace a source. Nothing is written if nothing differs.

        Raises:
            ConflictError: if ``revision`` is not the current one, or if another source of the
                campaign has the same text from the same place.
            ConfigurationError: if a field has a key in it and is too long without it.
        """
        with self._database.write(deletes=True) as conn:
            old = _source(conn, scope, campaign_id, source_id)
            _check_revision(old, revision)
            values = self._values(draft)
            if values == (old.title, old.text, old.url, old.dated and old.dated.isoformat()):
                return old
            others = _sources(conn, scope, campaign_id)
            _check_twin(values, [other for other in others if other.id != source_id])
            conn.execute(
                "UPDATE campaign_sources SET title = ?, content = ?, url = ?, dated = ?, "
                "revision = revision + 1, updated_at = ?, changed_by = ? "
                "WHERE id = ? AND org_id = ? AND user_id = ?",
                (*values, now(), scope.person, source_id, *owner(scope)),
            )
            self._changed(conn, scope, campaign_id, ActivityKind.SOURCE_CHANGED, values[0])
            return _source(conn, scope, campaign_id, source_id)

    def remove(self, scope: Scope, campaign_id: str, source_id: str, *, revision: int) -> None:
        """
        Raises:
            ConflictError: if ``revision`` is not the current one.
        """
        with self._database.write(deletes=True) as conn:
            old = _source(conn, scope, campaign_id, source_id)
            _check_revision(old, revision)
            conn.execute(
                "DELETE FROM campaign_sources WHERE id = ? AND org_id = ? AND user_id = ?",
                (source_id, *owner(scope)),
            )
            self._changed(conn, scope, campaign_id, ActivityKind.SOURCE_REMOVED, old.title)

    def _values(self, draft: SourceDraft) -> tuple[str, str, str, str | None]:
        """What is stored of a draft. In the place of a key it has "[REDACTED]", which can be
        longer than the key was. Nothing is cut for it.

        Raises:
            ConfigurationError: if a field is over its limit with that mark.
        """
        clean = self._database.clean(draft.model_dump(mode="json"))
        try:
            stored = SourceDraft.model_validate(clean)
        except ValidationError:
            raise ConfigurationError(
                "A field with a key or password in it is too long. Remove the key."
            ) from None
        dated = stored.dated.isoformat() if stored.dated else None
        return stored.title, stored.text, stored.url, dated

    def _changed(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        kind: ActivityKind,
        name: str,
    ) -> None:
        """Note the change in the campaign: its digest, its revision with who it was, and its
        log."""
        digest = digest_of(_sources(conn, scope, campaign_id))
        conn.execute(
            "UPDATE campaigns SET sources_digest = ?, revision = revision + 1, updated_at = ?, "
            "changed_by = ? WHERE id = ? AND org_id = ? AND user_id = ?",
            (digest, now(), scope.person, campaign_id, *owner(scope)),
        )
        log(conn, self._database, scope, campaign_id, ActivityEntry(kind=kind, note=name))


def copy_sources(conn: sqlite3.Connection, scope: Scope, campaign_id: str, copy_id: str) -> None:
    """Give the copy of a campaign the same sources, each as a new one."""
    moment = now()
    for source in _sources(conn, scope, campaign_id):
        conn.execute(
            "INSERT INTO campaign_sources (id, org_id, user_id, campaign_id, title, content, url, "
            "dated, revision, created_at, updated_at, changed_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (
                _new_id(),
                *owner(scope),
                copy_id,
                source.title,
                source.text,
                source.url,
                source.dated.isoformat() if source.dated else None,
                moment,
                moment,
                scope.person,
            ),
        )


def _sources(conn: sqlite3.Connection, scope: Scope, campaign_id: str) -> list[CampaignSource]:
    rows = conn.execute(
        "SELECT * FROM campaign_sources WHERE campaign_id = ? AND org_id = ? AND user_id = ? "
        "ORDER BY created_at, rowid",
        (campaign_id, *owner(scope)),
    ).fetchall()
    return [_from_row(row) for row in rows]


def _source(
    conn: sqlite3.Connection, scope: Scope, campaign_id: str, source_id: str
) -> CampaignSource:
    row = conn.execute(
        "SELECT * FROM campaign_sources "
        "WHERE id = ? AND campaign_id = ? AND org_id = ? AND user_id = ?",
        (source_id, campaign_id, *owner(scope)),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Source {source_id!r} not found.")
    return _from_row(row)


def _from_row(row: sqlite3.Row) -> CampaignSource:
    return CampaignSource(
        id=row["id"],
        campaign_id=row["campaign_id"],
        title=row["title"],
        text=row["content"],
        url=row["url"],
        dated=row["dated"],
        revision=row["revision"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        changed_by=row["changed_by"],
    )


def _check_revision(source: CampaignSource, revision: int) -> None:
    if source.revision != revision:
        by = f" by {source.changed_by}" if source.changed_by else ""
        raise ConflictError(
            f"The source {source.title!r} was changed{by} after you opened it. "
            "Your change was not saved."
        )


def _check_twin(values: tuple[str, str, str, str | None], others: list[CampaignSource]) -> None:
    """The research would list the two as one entry, where the campaign lists two sources."""
    title, text, url, _ = values
    twin = twin_of(title, text, url, others)
    if twin is not None:
        raise ConflictError(f"The campaign has this text already, as the source {twin.title!r}.")


def _new_id() -> str:
    return f"src-{uuid.uuid4().hex[:12]}"
