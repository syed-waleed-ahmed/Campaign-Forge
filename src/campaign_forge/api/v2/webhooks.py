"""Sending approved texts to the webhook of this server, and the log of what was sent."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from ...domain.delivery import Delivery, DeliveryMode, DeliveryStatus, Destination
from ...domain.scope import Scope
from ...services import Platform


class WebhookInfo(BaseModel):
    host: str | None = Field(
        description="Where approved texts are sent. The full address may hold a token, so only "
        "its host is here. Empty: no webhook."
    )
    problem: str | None = Field(description="Why nothing is sent, although it is set up.")
    on_approval: bool = Field(
        description="Every text is sent when it is approved, not only when you ask for it."
    )


class DeliveryRequest(BaseModel):
    version: int = Field(ge=1, description="The approved version to send.")


class DeliveryInfo(BaseModel):
    id: str = Field(description="The receiver gets it as `webhook-id`, the same every time.")
    campaign_id: str
    campaign_name: str
    content_id: str
    title: str
    version: int
    status: DeliveryStatus
    attempts: int
    http_status: int | None = Field(description="What the receiver answered last.")
    error: str = Field(
        description="Why the last attempt failed. Empty while the text is being sent."
    )
    created_at: datetime
    sent_by: str | None = Field(description="The member who sent it.")
    last_attempt_at: datetime | None
    next_attempt_at: datetime | None = Field(description="Only while it is waiting.")
    destination: Destination
    part: int | None = Field(description="The post or the email of the text. Empty: all of it.")
    target_name: str = Field(description="The channel in Buffer, or the sender in Brevo.")
    mode: DeliveryMode | None = Field(description="What is made there. Empty for the webhook.")
    due_at: datetime | None = Field(description="When Buffer publishes a scheduled post.")
    remote_id: str | None = Field(description="The id of what was made there.")
    remote_url: str | None = Field(description="Its address, if the service gave one.")


class DeliveryList(BaseModel):
    items: list[DeliveryInfo]
    next_before: str | None = Field(description="`before` for the next page. Empty on the last.")


def delivery_info(delivery: Delivery) -> DeliveryInfo:
    fields = delivery.model_dump(exclude={"item_id", "queued_at", "target", "digest"})
    return DeliveryInfo(content_id=delivery.item_id, **fields)


def add_webhook_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    webhooks = platform.webhooks

    @router.get("/webhook", response_model=WebhookInfo, tags=["webhook"])
    def get_webhook(scope: Scope = Depends(caller)) -> WebhookInfo:
        """How the webhook is set. The settings are in the environment of the server."""
        return WebhookInfo.model_validate(webhooks.state, from_attributes=True)

    @router.post(
        "/campaigns/{campaign_id}/content/{content_id}/deliveries",
        response_model=DeliveryInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["webhook"],
    )
    def send(
        campaign_id: str,
        content_id: str,
        body: DeliveryRequest,
        scope: Scope = Depends(caller),
    ) -> DeliveryInfo:
        """Send an approved version to the webhook, in the background.

        409 if this version is not approved, or if the server has no webhook. A version that
        is still waiting is not queued twice.
        """
        return delivery_info(webhooks.send(scope, campaign_id, content_id, body.version))

    @router.get("/webhook/deliveries", response_model=DeliveryList, tags=["webhook"])
    def list_deliveries(
        limit: int = Query(default=20, ge=1, le=100),
        before: str | None = None,
        campaign_id: str | None = None,
        content_id: str | None = None,
        scope: Scope = Depends(caller),
    ) -> DeliveryList:
        """What was sent to the webhook and what is waiting, newest first. The last 1,000 are
        kept. `GET /deliveries` has also what went to Buffer and Brevo."""
        found, following = webhooks.page(
            scope, limit=limit, before=before, campaign_id=campaign_id, item_id=content_id
        )
        return DeliveryList(items=[delivery_info(d) for d in found], next_before=following)

    @router.post(
        "/webhook/deliveries/{delivery_id}/repeat",
        response_model=DeliveryInfo,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["webhook"],
    )
    def repeat(delivery_id: str, scope: Scope = Depends(caller)) -> DeliveryInfo:
        """Send it again, if the version is still approved.

        A failed delivery keeps its id, so a receiver that did get it can leave it out. One
        that was delivered is sent as a new delivery. 409 for a delivery to Buffer or Brevo.
        """
        return delivery_info(webhooks.repeat(scope, delivery_id))
