"""What was sent to the webhook, and what still has to be (ADR-064)."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.delivery import Delivery, DeliveryStatus
from ..domain.scope import Scope
from ..exceptions import CapacityError, NotFoundError
from .activity import log
from .database import Database

#: How many deliveries of a user are kept. The oldest finished ones go first.
MAX_DELIVERIES_PER_SCOPE = 1000
#: How the log of the campaign names the end of a delivery.
_LOGGED_AS = {
    DeliveryStatus.DELIVERED: ActivityKind.TEXT_DELIVERED,
    DeliveryStatus.FAILED: ActivityKind.DELIVERY_FAILED,
}


class DeliveryStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        version: int,
        *,
        campaign_name: str,
        title: str,
        at: datetime,
    ) -> Delivery:
        """Note a new delivery, due at once. One that still waits for the same version is it.

        Raises:
            NotFoundError: if the text was deleted meanwhile.
        """
        owner = (scope.org_id, scope.user_id)
        with self._database.write() as conn:
            there = conn.execute(
                "SELECT 1 FROM content_items "
                "WHERE id = ? AND campaign_id = ? AND org_id = ? AND user_id = ?",
                (item_id, campaign_id, *owner),
            ).fetchone()
            if there is None:
                raise NotFoundError(f"Content {item_id!r} not found.")
            waiting = conn.execute(
                "SELECT * FROM webhook_deliveries WHERE item_id = ? AND number = ? "
                "AND status = ? AND org_id = ? AND user_id = ?",
                (item_id, version, DeliveryStatus.WAITING.value, *owner),
            ).fetchone()
            if waiting is not None:
                return _delivery(waiting)
            (count,) = conn.execute(
                "SELECT count(*) FROM webhook_deliveries WHERE org_id = ? AND user_id = ?", owner
            ).fetchone()
            if count >= MAX_DELIVERIES_PER_SCOPE:
                removed = conn.execute(
                    "DELETE FROM webhook_deliveries WHERE id IN (SELECT id FROM "
                    "webhook_deliveries WHERE org_id = ? AND user_id = ? AND status <> ? "
                    "ORDER BY created_at, id LIMIT ?)",
                    (
                        *owner,
                        DeliveryStatus.WAITING.value,
                        count - MAX_DELIVERIES_PER_SCOPE + 1,
                    ),
                ).rowcount
                if not removed:
                    raise CapacityError(f"{count} deliveries are waiting, which is the limit.")
            delivery_id = f"msg_{uuid.uuid4().hex}"
            conn.execute(
                "INSERT INTO webhook_deliveries (id, org_id, user_id, campaign_id, item_id, "
                "number, campaign_name, title, status, attempts, queued_at, next_attempt_at, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                (
                    delivery_id,
                    *owner,
                    campaign_id,
                    item_id,
                    version,
                    campaign_name,
                    title,
                    DeliveryStatus.WAITING.value,
                    _text(at),
                    _text(at),
                    _text(at),
                ),
            )
            _note_sender(conn, scope, delivery_id)
            return _delivery(_row(conn, scope, delivery_id))

    def get(self, scope: Scope, delivery_id: str) -> Delivery:
        with self._database.read() as conn:
            return _delivery(_row(conn, scope, delivery_id))

    def page(
        self,
        scope: Scope,
        *,
        limit: int,
        before: str | None = None,
        campaign_id: str | None = None,
        item_id: str | None = None,
    ) -> list[Delivery]:
        """Newest first. ``before`` is the id of the last delivery of the page before."""
        where, values = "org_id = ? AND user_id = ?", [scope.org_id, scope.user_id]
        for column, value in (("campaign_id", campaign_id), ("item_id", item_id)):
            if value is not None:
                where += f" AND {column} = ?"
                values.append(value)
        with self._database.read() as conn:
            if before is not None:
                last = _row(conn, scope, before)
                where += " AND (created_at, id) < (?, ?)"
                values += [last["created_at"], last["id"]]
            rows = conn.execute(
                f"SELECT * FROM webhook_deliveries WHERE {where} "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (*values, limit),
            ).fetchall()
        return [_delivery(row) for row in rows]

    def requeue(self, scope: Scope, delivery_id: str, *, at: datetime) -> Delivery:
        """Make a failed delivery due again. Another one stays as it is."""
        with self._database.write() as conn:
            changed = conn.execute(
                "UPDATE webhook_deliveries SET status = ?, attempts = 0, queued_at = ?, "
                "next_attempt_at = ?, http_status = NULL, error = '' "
                "WHERE id = ? AND status = ? AND org_id = ? AND user_id = ?",
                (
                    DeliveryStatus.WAITING.value,
                    _text(at),
                    _text(at),
                    delivery_id,
                    DeliveryStatus.FAILED.value,
                    scope.org_id,
                    scope.user_id,
                ),
            )
            if changed.rowcount:
                _note_sender(conn, scope, delivery_id)
            return _delivery(_row(conn, scope, delivery_id))

    # ------------------------------------------------------------------ #
    # For the sender, which works for every user of this server
    # ------------------------------------------------------------------ #
    def claim(self, *, at: datetime, until: datetime) -> tuple[Scope, Delivery] | None:
        """Take the delivery that has been due for longest, and count the attempt.

        Nobody else gets it before ``until``. If this process dies meanwhile, it is due again
        after that. The last error goes, so a waiting delivery without one is being sent.
        """
        with self._database.write() as conn:
            rows = conn.execute(
                "UPDATE webhook_deliveries SET attempts = attempts + 1, next_attempt_at = ?, "
                "last_attempt_at = ?, http_status = NULL, error = '' "
                "WHERE id = (SELECT id FROM webhook_deliveries "
                "WHERE status = ? AND next_attempt_at <= ? ORDER BY next_attempt_at, id LIMIT 1) "
                "RETURNING *",
                (_text(until), _text(at), DeliveryStatus.WAITING.value, _text(at)),
            ).fetchall()
        if not rows:
            return None
        return Scope(org_id=rows[0]["org_id"], user_id=rows[0]["user_id"]), _delivery(rows[0])

    def next_due(self) -> datetime | None:
        with self._database.read() as conn:
            (moment,) = conn.execute(
                "SELECT min(next_attempt_at) FROM webhook_deliveries WHERE status = ?",
                (DeliveryStatus.WAITING.value,),
            ).fetchone()
        return datetime.fromisoformat(moment) if moment else None

    def finish(
        self,
        scope: Scope,
        delivery_id: str,
        status: DeliveryStatus,
        *,
        http_status: int | None,
        error: str,
        next_attempt_at: datetime | None,
    ) -> None:
        """Note the result of an attempt. ``next_attempt_at`` is for one that still waits.

        The log of the campaign gets the last one.
        """
        with self._database.write() as conn:
            rows = conn.execute(
                "UPDATE webhook_deliveries SET status = ?, http_status = ?, error = ?, "
                "next_attempt_at = ? WHERE id = ? AND status = ? AND org_id = ? AND user_id = ? "
                "RETURNING *",
                (
                    status.value,
                    http_status,
                    self._database.clean(error),
                    _text(next_attempt_at) if next_attempt_at else None,
                    delivery_id,
                    DeliveryStatus.WAITING.value,
                    scope.org_id,
                    scope.user_id,
                ),
            ).fetchall()
            for row in rows:  # none if the campaign was deleted meanwhile
                if kind := _LOGGED_AS.get(status):
                    entry = ActivityEntry(
                        kind=kind,
                        by="program",
                        person=row["sent_by"],
                        item_id=row["item_id"],
                        version=row["number"],
                        note=row["error"],
                    )
                    log(conn, self._database, scope, row["campaign_id"], entry)


def _note_sender(conn: sqlite3.Connection, scope: Scope, delivery_id: str) -> None:
    """The member who asked for it, now or again: the attempts come later, by the program."""
    conn.execute(
        "UPDATE webhook_deliveries SET sent_by = ? WHERE id = ? AND org_id = ? AND user_id = ?",
        (scope.person, delivery_id, scope.org_id, scope.user_id),
    )


def _row(conn: sqlite3.Connection, scope: Scope, delivery_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM webhook_deliveries WHERE id = ? AND org_id = ? AND user_id = ?",
        (delivery_id, scope.org_id, scope.user_id),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Delivery {delivery_id!r} not found.")
    return row


def _delivery(row: sqlite3.Row) -> Delivery:
    return Delivery(
        id=row["id"],
        campaign_id=row["campaign_id"],
        item_id=row["item_id"],
        version=row["number"],
        campaign_name=row["campaign_name"],
        title=row["title"],
        status=row["status"],
        attempts=row["attempts"],
        http_status=row["http_status"],
        error=row["error"],
        created_at=row["created_at"],
        queued_at=row["queued_at"],
        sent_by=row["sent_by"],
        last_attempt_at=row["last_attempt_at"],
        next_attempt_at=row["next_attempt_at"],
    )


def _text(moment: datetime) -> str:
    # One format and one time zone, so that texts sort like the moments they stand for.
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")
