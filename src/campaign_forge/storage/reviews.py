"""What a person decided about the texts of a campaign: approvals and accepted notes
(ADR-048, ADR-049)."""

from __future__ import annotations

import json
import sqlite3
import uuid

from ..domain.activity import AcceptedNote, ActivityEntry, ActivityKind, Approval
from ..domain.campaign import BriefDraft
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConflictError, NotFoundError
from .activity import log
from .database import Database, now
from .scoped import check_campaign, newest_number, owner, touch

MAX_ACCEPTED_PER_CAMPAIGN = 1000
#: ``item_id`` of a note that is accepted in every text. NULL would not count as equal in
#: the UNIQUE constraint.
_EVERY_TEXT = ""


class ReviewStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------------ #
    # Approvals
    # ------------------------------------------------------------------ #
    def approvals(self, scope: Scope, campaign_id: str) -> dict[tuple[str, int], Approval]:
        """The approvals in a campaign, by text and version."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM approvals WHERE campaign_id = ? AND org_id = ? AND user_id = ?",
                (campaign_id, *owner(scope)),
            ).fetchall()
        return {(row["item_id"], row["number"]): _approval(row) for row in rows}

    def approve(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        *,
        version: int,
        brief: BriefDraft,
        settings: str,
    ) -> None:
        """Approve the newest version. Approving it again for the same ``settings`` (the
        digest of brief and brand) changes nothing. The brief is kept with the approval, to
        see later what has changed since.

        Raises:
            ConflictError: if ``version`` is not the newest any more.
        """
        with self._database.write() as conn:
            newest = newest_number(conn, scope, campaign_id, item_id)
            if newest != version:
                (name,) = conn.execute(
                    "SELECT saved_by FROM content_versions "
                    "WHERE item_id = ? AND number = ? AND org_id = ? AND user_id = ?",
                    (item_id, newest, *owner(scope)),
                ).fetchone()
                raise ConflictError(
                    f"Version {newest} was saved{f' by {name}' if name else ''} after you opened "
                    f"version {version}. Read it before you approve it."
                )
            known = conn.execute(
                "SELECT brief_digest FROM approvals "
                "WHERE item_id = ? AND number = ? AND org_id = ? AND user_id = ?",
                (item_id, version, *owner(scope)),
            ).fetchone()
            if known is not None and known["brief_digest"] == settings:
                return
            conn.execute(
                "INSERT OR REPLACE INTO approvals "
                "(item_id, number, org_id, user_id, campaign_id, brief_digest, brief_json, "
                "approved_at, approved_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item_id,
                    version,
                    *owner(scope),
                    campaign_id,
                    settings,
                    json.dumps(self._database.clean(brief.model_dump(mode="json"))),
                    now(),
                    scope.person,
                ),
            )
            self._log(conn, scope, campaign_id, ActivityKind.TEXT_APPROVED, item_id, version)

    def withdraw(self, scope: Scope, campaign_id: str, item_id: str, *, version: int) -> None:
        """Take an approval back. Without one, nothing happens."""
        with self._database.write() as conn:
            newest_number(conn, scope, campaign_id, item_id)  # the text is the caller's
            removed = conn.execute(
                "DELETE FROM approvals "
                "WHERE item_id = ? AND number = ? AND org_id = ? AND user_id = ?",
                (item_id, version, *owner(scope)),
            ).rowcount
            if removed:
                self._log(
                    conn, scope, campaign_id, ActivityKind.APPROVAL_WITHDRAWN, item_id, version
                )

    def _log(
        self,
        conn: sqlite3.Connection,
        scope: Scope,
        campaign_id: str,
        kind: ActivityKind,
        item_id: str,
        version: int,
    ) -> None:
        entry = ActivityEntry(kind=kind, item_id=item_id, version=version)
        log(conn, self._database, scope, campaign_id, entry)
        touch(conn, scope, campaign_id, now())

    # ------------------------------------------------------------------ #
    # Accepted notes
    # ------------------------------------------------------------------ #
    def accepted(self, scope: Scope, campaign_id: str) -> list[AcceptedNote]:
        """What a person marked as right in this campaign, oldest first."""
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM accepted_notes WHERE campaign_id = ? AND org_id = ? "
                "AND user_id = ? ORDER BY created_at, rowid",
                (campaign_id, *owner(scope)),
            ).fetchall()
        return [_accepted(row) for row in rows]

    def accept(
        self, scope: Scope, campaign_id: str, item_id: str | None, *, key: str, quote: str
    ) -> None:
        """Mark what ``key`` means as right in one text, or in all of them (``None``)."""
        with self._database.write() as conn:
            if item_id is None:
                check_campaign(conn, scope, campaign_id)
            else:
                newest_number(conn, scope, campaign_id, item_id)
            (count,) = conn.execute(
                "SELECT count(*) FROM accepted_notes "
                "WHERE campaign_id = ? AND org_id = ? AND user_id = ?",
                (campaign_id, *owner(scope)),
            ).fetchone()
            if count >= MAX_ACCEPTED_PER_CAMPAIGN:
                raise CapacityError(f"{count} notes are marked as right, which is the limit.")
            conn.execute(
                "INSERT OR IGNORE INTO accepted_notes "
                "(id, org_id, user_id, campaign_id, item_id, key, quote, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f"acc-{uuid.uuid4().hex[:12]}",
                    *owner(scope),
                    campaign_id,
                    item_id or _EVERY_TEXT,
                    self._database.clean(key),
                    self._database.clean(quote),
                    now(),
                ),
            )

    def undo(self, scope: Scope, campaign_id: str, accepted_id: str) -> None:
        with self._database.write() as conn:
            removed = conn.execute(
                "DELETE FROM accepted_notes "
                "WHERE id = ? AND campaign_id = ? AND org_id = ? AND user_id = ?",
                (accepted_id, campaign_id, *owner(scope)),
            ).rowcount
        if not removed:
            raise NotFoundError(f"Accepted note {accepted_id!r} not found.")


def _approval(row: sqlite3.Row) -> Approval:
    return Approval(
        item_id=row["item_id"],
        version=row["number"],
        brief_digest=row["brief_digest"],
        approved_at=row["approved_at"],
        approved_by=row["approved_by"],
    )


def _accepted(row: sqlite3.Row) -> AcceptedNote:
    return AcceptedNote(
        id=row["id"],
        item_id=row["item_id"] or None,
        key=row["key"],
        quote=row["quote"],
        created_at=row["created_at"],
    )
