"""The queue of what goes to other programs (ADR-064, ADR-070).

A delivery is a row in the database, and a thread of the server sends what is due. Nothing
waits for it, and what is not sent when the server stops is sent after the next start.

An attempt is made again by itself only if that cannot do harm. A webhook gets the same id
every time, so it can tell a repeat. Another service cannot: its request is noted before it
leaves (:data:`Depart`), and if no answer comes, a person has to look there first.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..domain.delivery import Delivery, DeliveryStatus, Destination
from ..domain.scope import Scope
from ..storage import DeliveryStore

#: The pause after each failed attempt. After the last one the delivery has failed.
RETRY_AFTER = (
    timedelta(seconds=15),
    timedelta(minutes=2),
    timedelta(minutes=10),
    timedelta(hours=1),
    timedelta(hours=5),
)
#: What waited longer, because no server ran, is not sent: by then nobody expects it.
MAX_WAIT = timedelta(hours=24)
#: Longer than an attempt usually takes. A delivery whose server died meanwhile is due after
#: that. An attempt that takes longer has lost its turn to the next one: it may neither send
#: what must not be repeated nor note its result.
_CLAIM = timedelta(minutes=2)
#: How often the sender looks for deliveries that another process has added.
_POLL_S = 30.0

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Attempt:
    """What became of one attempt. ``WAITING``: it may be made again."""

    status: DeliveryStatus
    error: str = ""
    #: What the other service said about it. It may quote the text, so no log gets it.
    said: str = ""
    http_status: int | None = None
    #: The service asks for this pause, which can be longer than ours.
    pause: timedelta = timedelta()
    remote_id: str | None = None
    remote_url: str | None = None


class _ClaimLost(Exception):
    """This attempt took too long, or its text was deleted: another one may be on its way."""


#: Called right before a request that must not be repeated. If it raises, nothing is sent.
Depart = Callable[[], None]
#: Makes one attempt for a delivery at the given moment.
Send = Callable[[Scope, Delivery, datetime, Depart], Attempt]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def delivery_page(
    store: DeliveryStore,
    scope: Scope,
    *,
    limit: int,
    before: str | None = None,
    campaign_id: str | None = None,
    item_id: str | None = None,
    destination: Destination | None = None,
) -> tuple[list[Delivery], str | None]:
    """Deliveries, newest first, and where the next page starts."""
    found = store.page(
        scope,
        limit=limit + 1,
        before=before,
        campaign_id=campaign_id,
        item_id=item_id,
        destination=destination,
    )
    return found[:limit], found[limit - 1].id if len(found) > limit else None


class DeliveryQueue:
    """Sends what is due for some destinations, one delivery after the other."""

    def __init__(
        self,
        store: DeliveryStore,
        name: str,
        destinations: tuple[Destination, ...],
        send: Send,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._name = name
        self._destinations = destinations
        self._send = send
        self._clock = clock
        self._wake = threading.Event()
        self._stop = False
        self._thread: threading.Thread | None = None

    def wake(self) -> None:
        """There is something new to send."""
        self._wake.set()

    def start(self) -> None:
        """Send in the background from now on, first what an earlier server left."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
            self._thread.start()

    def close(self, timeout: float = 5.0) -> None:
        """Stop. An attempt that is still on its way ends without its result."""
        self._stop = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        while not self._stop:
            self._wake.clear()
            wait = _POLL_S
            try:
                if self.send_next():
                    continue
                if due := self._store.next_due(self._destinations):
                    wait = min(wait, max(0.0, (due - self._clock()).total_seconds()))
            except Exception:  # such as a database that is locked: try again later
                if not self._stop:
                    logger.exception("The %s could not send.", self._name)
            self._wake.wait(wait)

    def send_next(self) -> bool:
        """Make one attempt for the delivery that is due first. False if none is."""
        now = self._clock()
        for scope, delivery in self._store.cut_off(self._destinations, at=now):
            in_doubt = delivery.destination.in_doubt
            self._finish(scope, delivery, Attempt(DeliveryStatus.UNKNOWN, in_doubt))
        claimed = self._store.claim(self._destinations, at=now, until=now + _CLAIM)
        if claimed is None:
            return False
        scope, delivery = claimed

        def depart() -> None:
            if not self._store.departs(scope, delivery, until=self._clock() + _CLAIM):
                raise _ClaimLost

        if now - delivery.queued_at > MAX_WAIT:
            error = "It waited for more than a day, so it was not sent."
            attempt = Attempt(DeliveryStatus.FAILED, error)
        else:
            try:
                attempt = self._send(scope, delivery, now, depart)
            except _ClaimLost:
                logger.warning("Delivery %s was not sent: its turn was over.", delivery.id)
                return True
        self._finish(scope, delivery, attempt)
        return True

    def _finish(self, scope: Scope, delivery: Delivery, attempt: Attempt) -> None:
        status, again = attempt.status, None
        if status is DeliveryStatus.WAITING:
            again = self._next_attempt(delivery, attempt.pause)
            if again is None:
                status = DeliveryStatus.FAILED
        noted = self._store.finish(
            scope,
            delivery,
            status,
            http_status=attempt.http_status,
            error=" ".join(filter(None, (attempt.error, attempt.said))),
            next_attempt_at=again,
            remote_id=attempt.remote_id,
            remote_url=attempt.remote_url,
        )
        if not noted:
            logger.warning(
                "Delivery %s, attempt %d: its result (%s) was not noted. Its text is gone, or "
                "its turn was over and another attempt has begun.",
                delivery.id,
                delivery.attempts,
                status.value,
            )
            return
        logger.info(
            "Delivery %s to the %s, attempt %d: %s. %s",
            delivery.id,
            delivery.destination.value,
            delivery.attempts,
            status.value,
            attempt.error,
        )

    def _next_attempt(self, delivery: Delivery, pause: timedelta) -> datetime | None:
        """When to try again. ``None``: too often already, or too late for this text."""
        if delivery.attempts > len(RETRY_AFTER):
            return None
        again = self._clock() + max(pause, RETRY_AFTER[delivery.attempts - 1])
        return again if again <= delivery.queued_at + MAX_WAIT else None
