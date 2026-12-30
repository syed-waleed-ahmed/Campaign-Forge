"""Brevo, which sends emails to a list of contacts (ADR-070): https://developers.brevo.com.

A campaign is made as a draft and nothing else: this module has no request that sends one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .outgoing import Service

KEY_SETTING = "CF_BREVO_API_KEY"
_ADDRESSES = (
    "If its account has a list of addresses that may use a key (Security, Authorized IPs), the "
    "address of this server has to be on it."
)
BREVO = Service(
    "Brevo",
    "https://api.brevo.com/v3",
    KEY_SETTING,
    key_help=f"Check {KEY_SETTING} on the server. {_ADDRESSES}",
    allowed_help=_ADDRESSES,
)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True, extra="ignore")


class BrevoSender(_Model):
    """An address that Brevo sends from."""

    id: int
    name: str | None = None
    email: str
    #: Its owner has confirmed it.
    active: bool = False


class NewEmail(_Model):
    #: What the campaign is called in Brevo. No reader sees it.
    name: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    preview_text: str = ""
    html: str = Field(min_length=11)
    sender_id: int


class EmailStats(_Model):
    """How a sent campaign did, in total. A number that Brevo does not give is ``None``."""

    sent: int | None = None
    delivered: int | None = None
    #: Readers who opened it, and how often it was opened.
    unique_views: int | None = Field(default=None, alias="uniqueViews")
    viewed: int | None = None
    #: The same without the opens that Apple Mail makes by itself.
    trackable_views: int | None = Field(default=None, alias="trackableViews")
    apple_opens: int | None = Field(default=None, alias="appleMppOpens")
    #: Clicks, and readers who clicked.
    clickers: int | None = None
    unique_clicks: int | None = Field(default=None, alias="uniqueClicks")
    hard_bounces: int | None = Field(default=None, alias="hardBounces")
    soft_bounces: int | None = Field(default=None, alias="softBounces")
    unsubscriptions: int | None = None
    complaints: int | None = None


class BrevoCampaign(_Model):
    """An email campaign as Brevo has it now."""

    id: int
    #: ``draft``, ``sent``, ``queued``, ``in_process`` and so on.
    status: str
    sent_at: datetime | None = Field(default=None, alias="sentDate")
    #: ``None`` before it was sent.
    stats: EmailStats | None = None


class BrevoClient:
    """
    Raises:
        ConfigurationError: if ``key`` cannot be a key.
    """

    def __init__(self, key: str, service: Service = BREVO) -> None:
        self._service = service.with_key(key)
        self._headers = {"api-key": self._service.key}

    def senders(self) -> tuple[BrevoSender, ...]:
        """
        Raises:
            ServiceError: if Brevo does not say.
        """
        data = self._service.request("GET", "/senders", headers=self._headers).data
        found = data.get("senders") if isinstance(data, dict) else None
        # An account without a sender may leave the list out.
        return tuple(self._service.read(BrevoSender, sender) for sender in found or ())

    def create_draft(self, email: NewEmail) -> int:
        """Make a campaign as a draft, and return its id. Never call it twice for one email
        unless the first time raised ``NotSentError``.

        Raises:
            NotSentError, RefusedError, InDoubtError: see there.
        """
        body: dict[str, Any] = {
            "name": email.name,
            "sender": {"id": email.sender_id},
            "subject": email.subject,
            "htmlContent": email.html,
        }
        if email.preview_text:
            body["previewText"] = email.preview_text
        reply = self._service.request("POST", "/emailCampaigns", headers=self._headers, body=body)
        made = reply.data.get("id") if isinstance(reply.data, dict) else None
        if not isinstance(made, int):
            raise self._service.unreadable()
        return made

    def campaign(self, campaign_id: int) -> BrevoCampaign:
        """A campaign with its state and its numbers.

        Raises:
            ServiceError: if Brevo does not say, or no longer has it.
        """
        data = self._service.request(
            "GET",
            f"/emailCampaigns/{campaign_id}",
            headers=self._headers,
            params={"statistics": "globalStats", "excludeHtmlContent": "true"},
        ).data
        campaign = self._service.read(BrevoCampaign, data)
        numbers = data.get("statistics") if isinstance(data, dict) else None
        total = numbers.get("globalStats") if isinstance(numbers, dict) else None
        if campaign.sent_at is None or total is None:
            return campaign
        return campaign.model_copy(update={"stats": self._service.read(EmailStats, total)})
