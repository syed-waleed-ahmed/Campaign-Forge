"""What was sent to the webhook, to Buffer and to Brevo, and what still has to be (ADR-064,
ADR-070)."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Collection, Mapping
from datetime import datetime, timezone
from typing import Any

from ..domain.activity import ActivityEntry, ActivityKind
from ..domain.delivery import Delivery, DeliveryStatus, Destination, Handover
from ..domain.scope import Scope
from ..exceptions import CapacityError, ConflictError, NotFoundError
from .activity import log
from .database import Database
from .scoped import check_campaign

#: How many deliveries of a user are kept, of the webhook and of the other services each. The
#: oldest finished ones go first.
MAX_DELIVERIES_PER_SCOPE = 1000
#: Of Buffer and Brevo, a row can be all that says that a post or an email is there, or may be,
#: and that is what stops a second one. Such a row goes last: after every failed try, and
#: after every row that a later one for the same post or email in the same place has replaced.
_SAYS_IT_IS_THERE = (
    f"(d.status <> '{DeliveryStatus.FAILED.value}' AND NOT EXISTS ("
    "SELECT 1 FROM webhook_deliveries AS later "
    "WHERE later.item_id = d.item_id AND later.number = d.number "
    "AND later.destination = d.destination AND later.part = d.part "
    f"AND later.target = d.target AND later.status <> '{DeliveryStatus.FAILED.value}' "
    "AND (later.created_at, later.id) > (d.created_at, d.id)))"
)
#: How the log of the campaign names the end of a delivery.
_LOGGED_AS = {
    DeliveryStatus.DELIVERED: ActivityKind.TEXT_DELIVERED,
    DeliveryStatus.FAILED: ActivityKind.DELIVERY_FAILED,
    DeliveryStatus.UNKNOWN: ActivityKind.DELIVERY_UNKNOWN,
}
_WEBHOOK = Destination.WEBHOOK.value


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
        """Note a new delivery to the webhook, due at once. One that still waits for the same
        version is it.

        Raises:
            NotFoundError: if the text was deleted meanwhile.
        """
        with self._database.write() as conn:
            _find_item(conn, scope, campaign_id, item_id)
            waiting = conn.execute(
                "SELECT * FROM webhook_deliveries WHERE item_id = ? AND number = ? "
                "AND destination = ? AND status = ? AND org_id = ? AND user_id = ?",
                (
                    item_id,
                    version,
                    _WEBHOOK,
                    DeliveryStatus.WAITING.value,
                    scope.org_id,
                    scope.user_id,
                ),
            ).fetchone()
            if waiting is not None:
                return _delivery(waiting)
            return _insert(
                conn,
                scope,
                at,
                campaign_id=campaign_id,
                item_id=item_id,
                number=version,
                campaign_name=campaign_name,
                title=title,
                destination=_WEBHOOK,
            )

    def add_part(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        version: int,
        handover: Handover,
        *,
        campaign_name: str,
        title: str,
        at: datetime,
        after: str | None = None,
    ) -> Delivery:
        """Note one post or email for another service, due at once.

        ``after`` is the id of the delivery that is there already, for a person who wants a
        second one. It has to be the last one, so two clicks cannot both be the second.

        Raises:
            ConflictError: if it is there, or on its way, or may be there. The message names
                the member who sent it, if a member did.
            NotFoundError: if the text was deleted meanwhile.
        """
        with self._database.write() as conn:
            _find_item(conn, scope, campaign_id, item_id)
            there = _there(conn, scope, item_id, version, handover.destination, handover.part)
            there = [d for d in there if d.status is not DeliveryStatus.FAILED]
            if handover.destination is Destination.BUFFER:  # each channel gets its own post
                there = [d for d in there if d.target == handover.target]
            if there and there[0].id != after:
                raise ConflictError(_already(there[0]))
            due = handover.due_at
            return _insert(
                conn,
                scope,
                at,
                campaign_id=campaign_id,
                item_id=item_id,
                number=version,
                campaign_name=campaign_name,
                title=title,
                destination=handover.destination.value,
                part=handover.part,
                target=handover.target,
                target_name=self._database.clean(handover.target_name),
                mode=handover.mode.value,
                due_at=_text(due) if due else None,
                digest=handover.digest,
            )

    def of_part(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        version: int,
        destination: Destination,
        part: int,
    ) -> list[Delivery]:
        """Every delivery of a post or an email in this version to a service, newest first."""
        with self._database.read() as conn:
            _find_item(conn, scope, campaign_id, item_id)
            return _there(conn, scope, item_id, version, destination, part)

    def parts_of(self, scope: Scope, campaign_id: str) -> list[Delivery]:
        """Where the posts and emails of a campaign stand, newest first: the last delivery of
        each, for every version and every channel.

        Raises:
            NotFoundError: if the caller has no such campaign.
        """
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM webhook_deliveries AS d WHERE org_id = ? AND user_id = ? "
                "AND campaign_id = ? AND destination <> ? AND NOT EXISTS ("
                "SELECT 1 FROM webhook_deliveries AS later WHERE later.item_id = d.item_id "
                "AND later.number = d.number AND later.destination = d.destination "
                "AND later.part = d.part AND later.target = d.target "
                "AND (later.created_at, later.id) > (d.created_at, d.id)) "
                "ORDER BY created_at DESC, id DESC",
                (scope.org_id, scope.user_id, campaign_id, _WEBHOOK),
            ).fetchall()
        return [_delivery(row) for row in rows]

    def made(self, scope: Scope, campaign_id: str, destination: Destination) -> list[Delivery]:
        """Every post or email of a campaign that a service made, newest first, and every one
        that it may have made. Two for the same channel are both there, unlike in
        :meth:`parts_of`.

        Raises:
            NotFoundError: if the caller has no such campaign.
        """
        with self._database.read() as conn:
            check_campaign(conn, scope, campaign_id)
            rows = conn.execute(
                "SELECT * FROM webhook_deliveries WHERE org_id = ? AND user_id = ? "
                "AND campaign_id = ? AND destination = ? AND (remote_id IS NOT NULL OR status = ?) "
                "ORDER BY created_at DESC, id DESC",
                (
                    scope.org_id,
                    scope.user_id,
                    campaign_id,
                    destination.value,
                    DeliveryStatus.UNKNOWN.value,
                ),
            ).fetchall()
        return [_delivery(row) for row in rows]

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
        destination: Destination | None = None,
    ) -> list[Delivery]:
        """Newest first. ``before`` is the id of the last delivery of the page before."""
        where, values = "org_id = ? AND user_id = ?", [scope.org_id, scope.user_id]
        only = destination.value if destination else None
        for column, value in (
            ("campaign_id", campaign_id),
            ("item_id", item_id),
            ("destination", only),
        ):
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
        """Make a failed delivery due again, for whoever asks now. Another one stays as it is."""
        with self._database.write() as conn:
            conn.execute(
                "UPDATE webhook_deliveries SET status = ?, attempts = 0, queued_at = ?, "
                "next_attempt_at = ?, http_status = NULL, error = '', sent_by = ? "
                "WHERE id = ? AND status = ? AND org_id = ? AND user_id = ?",
                (
                    DeliveryStatus.WAITING.value,
                    _text(at),
                    _text(at),
                    scope.person,
                    delivery_id,
                    DeliveryStatus.FAILED.value,
                    scope.org_id,
                    scope.user_id,
                ),
            )
            return _delivery(_row(conn, scope, delivery_id))

    # ------------------------------------------------------------------ #
    # For the sender, which works for every user of this server
    # ------------------------------------------------------------------ #
    def claim(
        self, destinations: Collection[Destination], *, at: datetime, until: datetime
    ) -> tuple[Scope, Delivery] | None:
        """Take the delivery that has been due for longest, and count the attempt.

        Nobody else gets it before ``until``. If this process dies meanwhile, it is due again
        after that, unless :meth:`departs` was called. The last error goes, so a waiting
        delivery without one is being sent.
        """
        names, marks = _names(destinations)
        with self._database.write() as conn:
            rows = conn.execute(
                "UPDATE webhook_deliveries SET attempts = attempts + 1, next_attempt_at = ?, "
                "last_attempt_at = ?, http_status = NULL, error = '' "
                "WHERE id = (SELECT id FROM webhook_deliveries "
                "WHERE status = ? AND sending = 0 AND next_attempt_at <= ? "
                f"AND destination IN ({marks}) ORDER BY next_attempt_at, id LIMIT 1) "
                "RETURNING *",
                (_text(until), _text(at), DeliveryStatus.WAITING.value, _text(at), *names),
            ).fetchall()
        return _with_scope(rows[0]) if rows else None

    def departs(self, scope: Scope, delivery: Delivery, *, until: datetime) -> bool:
        """Note that the request leaves now and must not be made again by itself.

        False if this attempt is no longer ours, because it took longer than its claim or the
        text was deleted: then nothing may be sent.
        """
        with self._database.write() as conn:
            changed = conn.execute(
                "UPDATE webhook_deliveries SET sending = 1, next_attempt_at = ? "
                "WHERE id = ? AND status = ? AND sending = 0 AND attempts = ? "
                "AND org_id = ? AND user_id = ?",
                (
                    _text(until),
                    delivery.id,
                    DeliveryStatus.WAITING.value,
                    delivery.attempts,
                    scope.org_id,
                    scope.user_id,
                ),
            ).rowcount
        return changed == 1

    def cut_off(
        self, destinations: Collection[Destination], *, at: datetime
    ) -> list[tuple[Scope, Delivery]]:
        """Deliveries whose request left, and whose server stopped before the answer came."""
        names, marks = _names(destinations)
        with self._database.read() as conn:
            rows = conn.execute(
                "SELECT * FROM webhook_deliveries WHERE status = ? AND sending = 1 "
                f"AND next_attempt_at <= ? AND destination IN ({marks})",
                (DeliveryStatus.WAITING.value, _text(at), *names),
            ).fetchall()
        return [_with_scope(row) for row in rows]

    def next_due(self, destinations: Collection[Destination]) -> datetime | None:
        names, marks = _names(destinations)
        with self._database.read() as conn:
            (moment,) = conn.execute(
                "SELECT min(next_attempt_at) FROM webhook_deliveries WHERE status = ? "
                f"AND destination IN ({marks})",
                (DeliveryStatus.WAITING.value, *names),
            ).fetchone()
        return datetime.fromisoformat(moment) if moment else None

    def finish(
        self,
        scope: Scope,
        delivery: Delivery,
        status: DeliveryStatus,
        *,
        http_status: int | None,
        error: str,
        next_attempt_at: datetime | None,
        remote_id: str | None = None,
        remote_url: str | None = None,
    ) -> bool:
        """Note the result of the attempt that ``delivery`` was taken for. ``next_attempt_at``
        is for one that still waits.

        False if nothing was noted. Then the campaign was deleted meanwhile, or the attempt took
        longer than its claim and another one has begun: the result of that one counts, and
        this one must not write over it.

        The log of the campaign gets the last one.
        """
        with self._database.write() as conn:
            rows = conn.execute(
                "UPDATE webhook_deliveries SET status = ?, http_status = ?, error = ?, "
                "next_attempt_at = ?, sending = 0, remote_id = ?, remote_url = ? "
                "WHERE id = ? AND status = ? AND attempts = ? AND org_id = ? AND user_id = ? "
                "RETURNING *",
                (
                    status.value,
                    http_status,
                    self._database.clean(error),
                    _text(next_attempt_at) if next_attempt_at else None,
                    remote_id,
                    remote_url,
                    delivery.id,
                    DeliveryStatus.WAITING.value,
                    delivery.attempts,
                    scope.org_id,
                    scope.user_id,
                ),
            ).fetchall()
            for row in rows:
                if kind := _LOGGED_AS.get(status):
                    to_webhook = row["destination"] == _WEBHOOK
                    entry = ActivityEntry(
                        kind=kind,
                        by="program",
                        person=row["sent_by"],
                        item_id=row["item_id"],
                        version=row["number"],
                        note=row["error"] or row["target_name"],
                        destination=None if to_webhook else row["destination"],
                        part=row["part"],
                        status=row["mode"],
                    )
                    log(conn, self._database, scope, row["campaign_id"], entry)
        return bool(rows)


def _names(destinations: Collection[Destination]) -> tuple[list[str], str]:
    """The values for ``destination IN (...)``, and a place for each."""
    return [destination.value for destination in destinations], ", ".join("?" for _ in destinations)


def _find_item(conn: sqlite3.Connection, scope: Scope, campaign_id: str, item_id: str) -> None:
    found = conn.execute(
        "SELECT 1 FROM content_items "
        "WHERE id = ? AND campaign_id = ? AND org_id = ? AND user_id = ?",
        (item_id, campaign_id, scope.org_id, scope.user_id),
    ).fetchone()
    if found is None:
        raise NotFoundError(f"Content {item_id!r} not found.")


def _there(
    conn: sqlite3.Connection,
    scope: Scope,
    item_id: str,
    version: int,
    destination: Destination,
    part: int,
) -> list[Delivery]:
    rows = conn.execute(
        "SELECT * FROM webhook_deliveries WHERE item_id = ? AND number = ? AND destination = ? "
        "AND part = ? AND org_id = ? AND user_id = ? ORDER BY created_at DESC, id DESC",
        (
            item_id,
            version,
            destination.value,
            part,
            scope.org_id,
            scope.user_id,
        ),
    ).fetchall()
    return [_delivery(row) for row in rows]


def _already(delivery: Delivery) -> str:
    """Why a second one is refused, with the member who sent the first one, to ask about it.

    The row is of the workspace that asks, so the name does not leave it.
    """
    state = {
        DeliveryStatus.WAITING: "is on its way there",
        DeliveryStatus.UNKNOWN: "may be there already",
    }.get(delivery.status, "is there already")
    what = "Post" if delivery.destination is Destination.BUFFER else "Email"
    by = f"{delivery.sent_by} sent it. " if delivery.sent_by else ""
    return (
        f"{what} {delivery.part} of version {delivery.version} {state}. "
        f"{by}Nothing was sent a second time."
    )


def _insert(
    conn: sqlite3.Connection, scope: Scope, at: datetime, **values: str | int | None
) -> Delivery:
    """A new row that is due at once. If the log is full, the oldest finished ones make room."""
    owner = (scope.org_id, scope.user_id)
    # The log of the webhook, which can send every text, never pushes out what is in Buffer.
    to_webhook = values["destination"] == _WEBHOOK
    group = "=" if to_webhook else "<>"
    (count,) = conn.execute(
        "SELECT count(*) FROM webhook_deliveries WHERE org_id = ? AND user_id = ? "
        f"AND destination {group} ?",
        (*owner, _WEBHOOK),
    ).fetchone()
    if count >= MAX_DELIVERIES_PER_SCOPE:
        first = "" if to_webhook else f"{_SAYS_IT_IS_THERE}, "
        removed = conn.execute(
            "DELETE FROM webhook_deliveries WHERE id IN (SELECT id FROM webhook_deliveries AS d "
            f"WHERE org_id = ? AND user_id = ? AND destination {group} ? AND status <> ? "
            f"ORDER BY {first}created_at, id LIMIT ?)",
            (
                *owner,
                _WEBHOOK,
                DeliveryStatus.WAITING.value,
                count - MAX_DELIVERIES_PER_SCOPE + 1,
            ),
        ).rowcount
        if not removed:
            raise CapacityError(f"{count} deliveries are waiting, which is the limit.")
    delivery_id = f"msg_{uuid.uuid4().hex}"
    row: Mapping[str, Any] = {
        "id": delivery_id,
        "org_id": scope.org_id,
        "user_id": scope.user_id,
        "status": DeliveryStatus.WAITING.value,
        "attempts": 0,
        "sent_by": scope.person,
        "queued_at": _text(at),
        "next_attempt_at": _text(at),
        "created_at": _text(at),
        **values,
    }
    conn.execute(
        f"INSERT INTO webhook_deliveries ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
        tuple(row.values()),
    )
    return _delivery(_row(conn, scope, delivery_id))


def _with_scope(row: sqlite3.Row) -> tuple[Scope, Delivery]:
    return Scope(org_id=row["org_id"], user_id=row["user_id"]), _delivery(row)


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
        destination=row["destination"],
        part=row["part"],
        target=row["target"],
        target_name=row["target_name"],
        mode=row["mode"],
        due_at=row["due_at"],
        remote_id=row["remote_id"],
        remote_url=row["remote_url"],
        digest=row["digest"],
    )


def _text(moment: datetime) -> str:
    # One format and one time zone, so that texts sort like the moments they stand for.
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")
