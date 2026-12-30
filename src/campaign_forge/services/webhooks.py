"""Sends approved texts to the webhook of this installation (ADR-064).

Off until ``CF_WEBHOOK_URL`` is set. A person asks for every delivery, or turns on
``CF_WEBHOOK_ON_APPROVAL``. The approval is read again before every attempt, so a text whose
approval was taken back is not sent later. :mod:`.deliveries` has the queue.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from ..config import Settings
from ..domain.campaign import Campaign
from ..domain.delivery import Delivery, DeliveryStatus, Destination
from ..domain.scope import Scope
from ..exceptions import CampaignForgeError, ConfigurationError, ConflictError, NotFoundError
from ..exports import artifact_markdown
from ..storage import DeliveryStore
from ..tools.webhook import Answer, Webhook
from .campaigns import Content
from .deliveries import Attempt, DeliveryQueue, Depart, delivery_page, utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ApprovedText:
    """A text that a person approved, and the campaign that it belongs to."""

    campaign: Campaign
    content: Content
    approved_at: datetime


#: Finds a version of a text by the ids of its campaign and itself. ``None``: not approved, or
#: the brief or the brand has changed since.
#: It raises ``NotFoundError`` if the caller has no such text.
FindApproved = Callable[[Scope, str, str, int], ApprovedText | None]


def approved_now(
    find_approved: FindApproved, scope: Scope, delivery: Delivery
) -> ApprovedText | Attempt:
    """The text of a delivery, if it may still go out. If not, how the attempt ends."""
    try:
        text = find_approved(scope, delivery.campaign_id, delivery.item_id, delivery.version)
    except NotFoundError:
        return Attempt(DeliveryStatus.FAILED, "The text does not exist any more.")
    except CampaignForgeError:
        logger.exception("The text of delivery %s could not be read.", delivery.id)
        return Attempt(DeliveryStatus.WAITING, "The text could not be read.")
    if text is None:
        error = "Not sent: it is no longer approved for the campaign as it is."
        return Attempt(DeliveryStatus.FAILED, error)
    return text


def not_approved(version: int) -> ConflictError:
    return ConflictError(
        f"Version {version} is not approved for the campaign as it is now. Approve it first."
    )


@dataclass(frozen=True)
class WebhookState:
    #: Where texts go, without the path, which may have a token in it.
    host: str | None
    #: Why nothing can be sent, although it is set up.
    problem: str | None
    on_approval: bool


class WebhookService:
    def __init__(
        self,
        store: DeliveryStore,
        settings: Settings,
        find_approved: FindApproved,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._queue = DeliveryQueue(
            store, "webhook", (Destination.WEBHOOK,), self._attempt, clock=clock
        )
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
            raise not_approved(version)
        delivery = self._store.add(
            scope,
            campaign_id,
            item_id,
            version,
            campaign_name=text.campaign.name,
            title=text.content.title,
            at=self._clock(),
        )
        self._queue.wake()
        return delivery

    def repeat(self, scope: Scope, delivery_id: str) -> Delivery:
        """Send it again.

        A failed delivery keeps its id: a receiver that has it already can see that. One that
        was delivered becomes a new delivery. One that is still waiting stays as it is.

        Raises:
            ConflictError: for a delivery to another service. A person looks there first, and
                then sends the post or the email again from its page.
        """
        found = self._store.get(scope, delivery_id)
        if found.destination is not Destination.WEBHOOK:
            raise ConflictError(
                f"This went to {found.destination.label}. Open its text to send it again."
            )
        if found.status is DeliveryStatus.WAITING:
            return found
        if found.status is DeliveryStatus.DELIVERED or self._webhook is None:
            return self.send(scope, found.campaign_id, found.item_id, found.version)
        repeated = self._store.requeue(scope, delivery_id, at=self._clock())
        self._queue.wake()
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
        """Deliveries to the webhook, newest first, and where the next page starts."""
        return delivery_page(
            self._store,
            scope,
            limit=limit,
            before=before,
            campaign_id=campaign_id,
            item_id=item_id,
            destination=Destination.WEBHOOK,
        )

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
        if self._webhook is not None:
            self._queue.start()

    def close(self, timeout: float = 5.0) -> None:
        """Stop. An attempt that is still on its way counts as failed, and is made again."""
        self._queue.close(timeout)

    def send_next(self) -> bool:
        """Make one attempt for the delivery that is due first. False if none is."""
        return self._webhook is not None and self._queue.send_next()

    def _attempt(self, scope: Scope, delivery: Delivery, now: datetime, depart: Depart) -> Attempt:
        assert self._webhook is not None  # send_next
        text = approved_now(self._find_approved, scope, delivery)
        if isinstance(text, Attempt):
            return text
        # The receiver can tell a repeat by its id, so ``depart`` is not needed.
        return _attempt(self._webhook.send(delivery.id, int(now.timestamp()), _message(text)))


def _attempt(answer: Answer) -> Attempt:
    status = DeliveryStatus.DELIVERED
    if answer.error:
        status = DeliveryStatus.WAITING if answer.temporary else DeliveryStatus.FAILED
    return Attempt(status, answer.error, http_status=answer.http_status)


def _message(text: ApprovedText) -> bytes:
    """The body of a delivery. docs/WEBHOOK.md describes it for the people who receive it."""
    item, version = text.content.item, text.content.version
    message = {
        "type": "text.approved",
        "timestamp": text.approved_at.astimezone(timezone.utc).isoformat(),
        "data": {
            "campaign_id": item.campaign_id,
            "campaign_name": text.campaign.name,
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
