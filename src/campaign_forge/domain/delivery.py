"""What goes from here to another program: a text to the webhook of this installation (ADR-064),
a post to Buffer and an email to Brevo (ADR-070)."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Destination(str, Enum):
    WEBHOOK = "webhook"
    #: These two cannot recognise a repeat: the same request again makes a second post.
    BUFFER = "buffer"
    BREVO = "brevo"

    @property
    def label(self) -> str:
        """Its name for people."""
        return self.value.capitalize()

    @property
    def in_doubt(self) -> str:
        """What to say if nobody knows whether something arrived."""
        return f"We do not know if it arrived. Look in {self.label} first."


class DeliveryStatus(str, Enum):
    #: Not sent yet, or it failed and is tried again at ``next_attempt_at``.
    WAITING = "waiting"
    DELIVERED = "delivered"
    #: It is not tried again by itself.
    FAILED = "failed"
    #: The request left, and no answer says what became of it. Only for a destination that
    #: cannot recognise a repeat, so a person has to look there first.
    UNKNOWN = "unknown"


class DeliveryMode(str, Enum):
    """What is made there. Nothing is ever published or sent at once."""

    DRAFT = "draft"
    SCHEDULED = "scheduled"


class Handover(BaseModel):
    """One post or one email for another service, as a person chose it."""

    model_config = ConfigDict(frozen=True)

    destination: Destination
    #: Its place in the text, from 1.
    part: int = Field(ge=1)
    #: The channel in Buffer or the sender in Brevo: its id there, and its name for people.
    target: str
    target_name: str
    mode: DeliveryMode = DeliveryMode.DRAFT
    #: When Buffer publishes a scheduled post.
    due_at: datetime | None = None
    #: What stands for the words as they were when the person sent them off. If they are
    #: others when the request is about to leave, it does not leave.
    digest: str = Field(min_length=1)


class Delivery(BaseModel):
    """One approved version of a text, or one post or email of it, on its way."""

    model_config = ConfigDict(frozen=True)

    #: A webhook gets the same id with every attempt.
    id: str
    campaign_id: str
    item_id: str
    version: int = Field(ge=1)
    #: What the campaign and the text were called when it was queued.
    campaign_name: str
    title: str
    status: DeliveryStatus
    attempts: int
    #: What the receiver answered last.
    http_status: int | None
    #: Why the last attempt failed. Empty while it is being sent.
    error: str
    created_at: datetime
    #: When a person asked for it the last time.
    queued_at: datetime
    #: The name of the member who did. Empty for the user of the computer and for an API key.
    sent_by: str | None = None
    last_attempt_at: datetime | None
    next_attempt_at: datetime | None

    destination: Destination = Destination.WEBHOOK
    #: The post or the email in the text, from 1. ``None``: the whole text.
    part: int | None = None
    #: The channel in Buffer or the sender in Brevo: its id there, and its name for people.
    target: str = ""
    target_name: str = ""
    #: ``None`` for the webhook.
    mode: DeliveryMode | None = None
    #: When Buffer publishes a scheduled post.
    due_at: datetime | None = None
    #: What was made there: its id, and its address if the service told one.
    remote_id: str | None = None
    remote_url: str | None = None
    #: See :class:`Handover`. ``None`` for the webhook, which gets the text as it is then.
    digest: str | None = None
