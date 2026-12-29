"""Sends approved texts to the webhook of this installation (ADR-064).

Off until ``CF_WEBHOOK_URL`` is set. A person asks for every delivery, or turns on
``CF_WEBHOOK_ON_APPROVAL``. The approval is read again before every attempt, so a text whose
approval was taken back is not sent later.

A delivery is a row in the database, and one thread of the server sends what is due. Nothing
waits for it, and what is not sent when the server stops is sent after the next start.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..config import Settings
from ..domain.delivery import Delivery, DeliveryStatus
from ..domain.scope import Scope
from ..exceptions import CampaignForgeError, ConfigurationError, ConflictError, NotFoundError
from ..exports import artifact_markdown
from ..storage import DeliveryStore
from ..tools.webhook import Answer, Webhook
from .campaigns import Content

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
#: Longer than any attempt takes. A delivery whose server died meanwhile is due after that.
_CLAIM = timedelta(minutes=2)
#: How often the sender looks for deliveries that another process has added.
_POLL_S = 30.0

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ApprovedText:
    """What this module has to know about a text that a person approved."""

    campaign_name: str
    content: Content
    approved_at: datetime


#: Finds a version of a text by the ids of its campaign and itself. ``None``: not approved, or
#: the brief or the brand has changed since.
#: It raises ``NotFoundError`` if the caller has no such text.
FindApproved = Callable[[Scope, str, str, int], ApprovedText | None]


@dataclass(frozen=True)
class WebhookState:
    #: Where texts go, without the path, which may have a token in it.
    host: str | None
    #: Why nothing can be sent, although it is set up.
    problem: str | None
    on_approval: bool


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WebhookService:
    def __init__(
        self,
        store: DeliveryStore,
        settings: Settings,
        find_approved: FindApproved,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._store = store
        self._find_approved = find_approved
        self._clock = clock
        self._webhook: Webhook | None = None
        self._problem: str | None = None
        self._on_approval = settings.webhook_on_approval
        if url := settings.secret("webhook_url"):
            try:
                self._webhook = Webhook.configured(
                    url,
                    settings.secret("webhook_secret") or "",
                    settings.webhook_private_host_names,
                )
            except ConfigurationError as exc:
                self._problem = str(exc)
                logger.warning("The webhook is off: %s", exc)
        self._wake = threading.Event()
        self._stop = False
        self._thread: threading.Thread | None = None

    @property
    def state(self) -> WebhookState:
        host = self._webhook.host if self._webhook else None
        return WebhookState(host, self._problem, self._on_approval)

    # ------------------------------------------------------------------ #
    # For people
    # ------------------------------------------------------------------ #
    def send(self, scope: Scope, campaign_id: str, item_id: str, version: int) -> Delivery:
        """Send an approved version in the background.

        Raises:
            ConflictError: if there is no webhook, or nobody approved this version.
            NotFoundError: if the caller has no such text.
        """
        text = self._find_approved(scope, campaign_id, item_id, version)
        if self._webhook is None:
            raise ConflictError(self._problem or "No webhook is set up on this server.")
        if text is None:
            raise ConflictError(
                f"Version {version} is not approved for the campaign as it is now. "
                "Approve it first."
            )
        delivery = self._store.add(
            scope,
            campaign_id,
            item_id,
            version,
            campaign_name=text.campaign_name,
            title=text.content.title,
            at=self._clock(),
        )
        self._wake.set()
        return delivery

    def repeat(self, scope: Scope, delivery_id: str) -> Delivery:
        """Send it again.

        A failed delivery keeps its id: a receiver that has it already can see that. One that
        was delivered becomes a new delivery. One that is still waiting stays as it is.
        """
        found = self._store.get(scope, delivery_id)
        if found.status is DeliveryStatus.WAITING:
            return found
        if found.status is DeliveryStatus.DELIVERED or self._webhook is None:
            return self.send(scope, found.campaign_id, found.item_id, found.version)
        repeated = self._store.requeue(scope, delivery_id, at=self._clock())
        self._wake.set()
        return repeated

    def page(
        self,
        scope: Scope,
        *,
        limit: int,
        before: str | None = None,
        campaign_id: str | None = None,
        item_id: str | None = None,
    ) -> tuple[list[Delivery], str | None]:
        """Deliveries, newest first, and where the next page starts."""
        found = self._store.page(
            scope, limit=limit + 1, before=before, campaign_id=campaign_id, item_id=item_id
        )
        return found[:limit], found[limit - 1].id if len(found) > limit else None

    def approved(self, scope: Scope, campaign_id: str, item_id: str, version: int) -> None:
        """A person has just approved this version. Whatever goes wrong here, that stands."""
        if self._webhook is None or not self._on_approval:
            return
        try:
            self.send(scope, campaign_id, item_id, version)
        except Exception:
            logger.exception("An approved text could not be queued for the webhook.")

    # ------------------------------------------------------------------ #
    # The sender
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        """Send in the background from now on, first what an earlier server left."""
        if self._webhook is not None and self._thread is None:
            self._thread = threading.Thread(target=self._run, name="webhook", daemon=True)
            self._thread.start()

    def close(self, timeout: float = 5.0) -> None:
        """Stop. An attempt that is still on its way counts as failed, and is made again."""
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
                if due := self._store.next_due():
                    wait = min(wait, max(0.0, (due - self._clock()).total_seconds()))
            except Exception:  # such as a database that is locked: try again later
                if not self._stop:
                    logger.exception("The webhook could not send.")
            self._wake.wait(wait)

    def send_next(self) -> bool:
        """Make one attempt for the delivery that is due first. False if none is."""
        webhook, now = self._webhook, self._clock()
        if webhook is None:
            return False
        claimed = self._store.claim(at=now, until=now + _CLAIM)
        if claimed is None:
            return False
        scope, delivery = claimed
        answer = self._attempt(webhook, scope, delivery, now)
        status, again = DeliveryStatus.FAILED, None
        if not answer.error:
            status = DeliveryStatus.DELIVERED
        elif answer.temporary and delivery.attempts <= len(RETRY_AFTER):
            status = DeliveryStatus.WAITING
            again = self._clock() + RETRY_AFTER[delivery.attempts - 1]
        self._store.finish(
            scope,
            delivery.id,
            status,
            http_status=answer.http_status,
            error=answer.error,
            next_attempt_at=again,
        )
        logger.info(
            "Webhook delivery %s, attempt %d: %s. %s",
            delivery.id,
            delivery.attempts,
            status.value,
            answer.error,
        )
        return True

    def _attempt(self, webhook: Webhook, scope: Scope, delivery: Delivery, now: datetime) -> Answer:
        if now - delivery.queued_at > MAX_WAIT:
            return Answer(error="It waited for more than a day, so it was not sent.")
        try:
            text = self._find_approved(
                scope, delivery.campaign_id, delivery.item_id, delivery.version
            )
        except NotFoundError:
            return Answer(error="The text does not exist any more.")
        except CampaignForgeError:
            logger.exception("Webhook delivery %s could not be read.", delivery.id)
            return Answer(error="The text could not be read.", temporary=True)
        if text is None:
            return Answer(error="Not sent: it is no longer approved for the campaign as it is.")
        return webhook.send(delivery.id, int(now.timestamp()), _message(text))


def _message(text: ApprovedText) -> bytes:
    """The body of a delivery. docs/WEBHOOK.md describes it for the people who receive it."""
    item, version = text.content.item, text.content.version
    message = {
        "type": "text.approved",
        "timestamp": text.approved_at.astimezone(timezone.utc).isoformat(),
        "data": {
            "campaign_id": item.campaign_id,
            "campaign_name": text.campaign_name,
            "content_id": item.id,
            "kind": item.kind,
            "title": text.content.title,
            "version": version.number,
            "language": version.artifact.language,
            "simulated": version.simulated,  # the offline demo wrote it: never publish it
            "content": version.artifact.data,
            "markdown": artifact_markdown(version.artifact),
        },
    }
    return json.dumps(message, ensure_ascii=False).encode()
