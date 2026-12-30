"""A text on its way to the webhook of this installation (ADR-064)."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DeliveryStatus(str, Enum):
    #: Not sent yet, or it failed and is tried again at ``next_attempt_at``.
    WAITING = "waiting"
    DELIVERED = "delivered"
    #: It is not tried again by itself.
    FAILED = "failed"


class Delivery(BaseModel):
    """One approved version of a text, sent once or, after an error, a few times."""

    model_config = ConfigDict(frozen=True)

    #: The receiver gets the same id with every attempt.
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
