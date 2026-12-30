"""Sending a post to Buffer and an email to Brevo, and where each of them stands (ADR-070)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ...domain.delivery import Destination
from ...domain.scope import Scope
from ...services import Platform
from ...services.connectors import ChannelChoice, EmailOffer, Past, PostOffer
from ..models import ErrorResponse
from .webhooks import DeliveryInfo, DeliveryList, delivery_info


class ConnectionInfo(BaseModel):
    connected: bool = Field(description="Its key is set on the server. Nobody has tried it yet.")
    problem: str | None = Field(description="Why nothing can go there, although the key is set.")


class ConnectorsInfo(BaseModel):
    buffer: ConnectionInfo
    brevo: ConnectionInfo


class ChannelInfo(BaseModel):
    """A channel in Buffer, and what holds for this post there."""

    id: str
    name: str
    network: str = Field(description="Such as LinkedIn.")
    timezone: str | None = Field(description="Such as Europe/Rome. The day of a post begins there.")
    fits: bool = Field(description="The post is for this network.")
    problem: str | None = Field(description="Why nothing can go there now.")
    length: int = Field(description="Of the text, as the network counts it.")
    limit: int | None = Field(description="What the network takes. Empty if it is not known here.")
    only_draft: list[str] = Field(description="Why it cannot be scheduled. Empty if it can.")
    notes: list[str]
    there: DeliveryInfo | None = Field(
        description="What this version of the post has there already, or may have. To make a "
        "second one, send its id as `after`."
    )
    failure: str = Field(description="Why the last try did not get there. Empty if it did.")


class PostOfferInfo(BaseModel):
    platform: str = Field(description="What the post was written for, in the words of the text.")
    text: str = Field(description="Exactly what Buffer gets.")
    link: str = Field(description="The tagged link in it. Empty without a landing page.")
    picture: str = Field(description="The idea for a picture. This app makes none.")
    date: dt.date | None = Field(description="Its day in the calendar.")
    channels: list[ChannelInfo] = Field(description="Those of its network first.")


class SenderInfo(BaseModel):
    id: int
    name: str | None
    email: str


class EmailOfferInfo(BaseModel):
    subject: str
    preview_text: str
    html: str = Field(description="The email for reading. It has no markup of the text itself.")
    link: str = Field(description="The tagged link in it. Empty without a landing page.")
    date: dt.date | None = Field(description="Its day in the calendar.")
    notes: list[str]
    senders: list[SenderInfo] = Field(description="Only those that Brevo sends from.")
    there: DeliveryInfo | None = Field(
        description="What this version of the email has there already, or may have."
    )
    failure: str = Field(description="Why the last try did not get there. Empty if it did.")


class PostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="The approved version to send.")
    channel_id: str = Field(min_length=1, max_length=200)
    due_at: AwareDatetime | None = Field(
        default=None,
        description="Buffer publishes the post at this moment, on its day in the calendar. "
        "Without it, it is a draft.",
    )
    after: str | None = Field(
        default=None,
        max_length=100,
        description="The id of the delivery that is there already, to make a second post.",
    )


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="The approved version to send.")
    sender_id: int
    after: str | None = Field(
        default=None,
        max_length=100,
        description="The id of the delivery that is there already, to make a second draft.",
    )


def _channel(choice: ChannelChoice) -> ChannelInfo:
    return ChannelInfo(
        id=choice.channel.id,
        name=choice.channel.title,
        network=choice.network,
        timezone=choice.channel.timezone,
        fits=choice.fits,
        problem=choice.problem,
        length=choice.length,
        limit=choice.limit,
        only_draft=list(choice.only_draft),
        notes=list(choice.notes),
        there=_there(choice.past),
        failure=choice.past.failure,
    )


def _there(past: Past) -> DeliveryInfo | None:
    return delivery_info(past.there) if past.there else None


def _post(offer: PostOffer) -> PostOfferInfo:
    return PostOfferInfo(
        platform=offer.entry.part.channel,
        text=offer.text,
        link=offer.entry.link,
        picture=offer.picture,
        date=offer.entry.date,
        channels=[_channel(choice) for choice in offer.choices],
    )


def _email(offer: EmailOffer) -> EmailOfferInfo:
    return EmailOfferInfo(
        subject=offer.subject,
        preview_text=offer.preview_text,
        html=offer.html,
        link=offer.entry.link,
        date=offer.entry.date,
        notes=list(offer.notes),
        senders=[SenderInfo.model_validate(s, from_attributes=True) for s in offer.senders],
        there=_there(offer.past),
        failure=offer.past.failure,
    )


def add_connector_routes(
    router: APIRouter, platform: Platform, caller: Callable[..., Scope]
) -> None:
    connectors = platform.connectors
    part = "/campaigns/{campaign_id}/content/{content_id}/parts/{part}"
    unreachable: dict[int | str, dict[str, Any]] = {
        502: {"model": ErrorResponse, "description": "Buffer or Brevo refused or did not answer"}
    }
    version = Query(ge=1, description="The approved version.")

    @router.get("/connectors", response_model=ConnectorsInfo, tags=["connectors"])
    def get_connectors(scope: Scope = Depends(caller)) -> ConnectorsInfo:
        """Whether this server has a key for Buffer and for Brevo. Asks neither of them."""
        buffer, brevo = map(connectors.connection, (Destination.BUFFER, Destination.BREVO))
        return ConnectorsInfo(
            buffer=ConnectionInfo.model_validate(buffer, from_attributes=True),
            brevo=ConnectionInfo.model_validate(brevo, from_attributes=True),
        )

    @router.get(
        f"{part}/buffer",
        response_model=PostOfferInfo,
        responses=unreachable,
        tags=["connectors"],
    )
    def get_post_offer(
        campaign_id: str,
        content_id: str,
        part: int,
        version: int = version,
        scope: Scope = Depends(caller),
    ) -> PostOfferInfo:
        """What Buffer would get for an approved post, and the channels it can go to.

        409 if this version is not approved, or Buffer is not connected.
        """
        return _post(connectors.post_offer(scope, campaign_id, content_id, version, part))

    @router.post(
        f"{part}/buffer",
        response_model=DeliveryInfo,
        status_code=status.HTTP_202_ACCEPTED,
        responses=unreachable,
        tags=["connectors"],
    )
    def send_post(
        campaign_id: str,
        content_id: str,
        part: int,
        body: PostRequest,
        scope: Scope = Depends(caller),
    ) -> DeliveryInfo:
        """Send an approved post to Buffer, in the background: as a draft, or for its day.

        409 if that is not possible, or if this version of the post went to this channel
        already. Buffer cannot tell a repeat, so a second one needs `after`.
        """
        delivery = connectors.send_post(
            scope,
            campaign_id,
            content_id,
            body.version,
            part,
            channel_id=body.channel_id,
            due_at=body.due_at,
            after=body.after,
        )
        return delivery_info(delivery)

    @router.get(
        f"{part}/brevo",
        response_model=EmailOfferInfo,
        responses=unreachable,
        tags=["connectors"],
    )
    def get_email_offer(
        campaign_id: str,
        content_id: str,
        part: int,
        version: int = version,
        scope: Scope = Depends(caller),
    ) -> EmailOfferInfo:
        """What Brevo would get for an approved email, and the senders it can come from.

        409 if this version is not approved, or Brevo is not connected.
        """
        return _email(connectors.email_offer(scope, campaign_id, content_id, version, part))

    @router.post(
        f"{part}/brevo",
        response_model=DeliveryInfo,
        status_code=status.HTTP_202_ACCEPTED,
        responses=unreachable,
        tags=["connectors"],
    )
    def send_email(
        campaign_id: str,
        content_id: str,
        part: int,
        body: EmailRequest,
        scope: Scope = Depends(caller),
    ) -> DeliveryInfo:
        """Make an approved email a draft in Brevo, in the background. Nothing here sends it.

        409 if that is not possible, or if this version of the email went to Brevo already.
        """
        delivery = connectors.send_email(
            scope,
            campaign_id,
            content_id,
            body.version,
            part,
            sender_id=body.sender_id,
            after=body.after,
        )
        return delivery_info(delivery)

    @router.get(
        "/campaigns/{campaign_id}/deliveries",
        response_model=list[DeliveryInfo],
        tags=["connectors"],
    )
    def list_sent_parts(campaign_id: str, scope: Scope = Depends(caller)) -> list[DeliveryInfo]:
        """Where the posts and emails of a campaign stand in Buffer and Brevo: the last delivery
        of each, for every version and every channel."""
        return [delivery_info(delivery) for delivery in connectors.sent(scope, campaign_id)]

    @router.get("/deliveries", response_model=DeliveryList, tags=["connectors"])
    def list_all_deliveries(
        limit: int = Query(default=20, ge=1, le=100),
        before: str | None = None,
        campaign_id: str | None = None,
        scope: Scope = Depends(caller),
    ) -> DeliveryList:
        """What went to the webhook, to Buffer and to Brevo, and what waits, newest first."""
        found, following = platform.deliveries(
            scope, limit=limit, before=before, campaign_id=campaign_id
        )
        return DeliveryList(items=[delivery_info(d) for d in found], next_before=following)
