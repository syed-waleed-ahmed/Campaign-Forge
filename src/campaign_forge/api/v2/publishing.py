"""The endpoints of links, the calendar and the files for other tools (ADR-057)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from ...domain.scope import Scope
from ...services import Platform
from ...services.links import MAX_URL_CHARS
from ...services.publishing import Entry, ExportFile, Publication


class LandingPageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(
        max_length=MAX_URL_CHARS + 100,
        description="Where the campaign's links lead, with https://. Empty removes it.",
    )


class EntryInfo(BaseModel):
    """An ad, a post or an email in the newest version of its text."""

    tag: str = Field(description="`utm_content` of its link, such as `ads-2-v1`.")
    content_id: str
    title: str = Field(description="The text it is in.")
    version: int
    number: int = Field(description="Its place in the text, from 1.")
    kind: Literal["ad", "post", "email"]
    channel: str
    format: str = Field(description="What it is in its channel, such as a reel.")
    label: str = Field(description="Its first words.")


class LinkInfo(EntryInfo):
    url: str


class LinksInfo(BaseModel):
    landing_url: str
    links: list[LinkInfo] = Field(description="Empty as long as there is no landing page.")


class CalendarEntryInfo(EntryInfo):
    day: int = Field(description="The day of the campaign, from 1.")
    date: dt.date | None = Field(description="Empty without a start date.")


class CalendarInfo(BaseModel):
    start: dt.date | None
    entries: list[CalendarEntryInfo]


def _entry(entry: Entry) -> EntryInfo:
    return EntryInfo(
        tag=str(entry.tag),
        content_id=entry.content.item.id,
        title=entry.content.title,
        version=entry.content.version.number,
        number=entry.part.number,
        kind=entry.part.kind,
        channel=entry.part.channel,
        format=entry.part.format,
        label=entry.part.label,
    )


def _links_info(published: Publication) -> LinksInfo:
    return LinksInfo(
        landing_url=published.landing_url,
        links=[
            LinkInfo(**_entry(entry).model_dump(), url=entry.link)
            for entry in published.entries
            if entry.link
        ],
    )


def _calendar_info(published: Publication) -> CalendarInfo:
    return CalendarInfo(
        start=published.start,
        entries=[
            CalendarEntryInfo(**_entry(entry).model_dump(), day=entry.part.day, date=entry.date)
            for entry in published.calendar()
        ],
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    publishing, results = platform.publishing, platform.results
    path = "/campaigns/{campaign_id}"

    @router.get(f"{path}/links", response_model=LinksInfo, tags=["publishing"])
    def get_links(campaign_id: str, scope: Scope = Depends(caller)) -> LinksInfo:
        """The address for every ad, post and email, with tags that say where a visit began."""
        return _links_info(publishing.view(scope, campaign_id))

    @router.put(f"{path}/landing-page", response_model=LinksInfo, tags=["publishing"])
    def set_landing_page(
        campaign_id: str, body: LandingPageRequest, scope: Scope = Depends(caller)
    ) -> LinksInfo:
        """Set the page that the links lead to. Nobody opens it here."""
        results.set_landing_url(scope, campaign_id, body.url)
        return _links_info(publishing.view(scope, campaign_id))

    @router.get(f"{path}/calendar", response_model=CalendarInfo, tags=["publishing"])
    def get_calendar(campaign_id: str, scope: Scope = Depends(caller)) -> CalendarInfo:
        """The posts and emails by day."""
        return _calendar_info(publishing.view(scope, campaign_id))

    @router.get(
        f"{path}/exports/{{file}}",
        response_class=Response,
        responses={
            200: {
                "description": "The file, as a download.",
                "content": {"application/octet-stream": {}},
            }
        },
        tags=["publishing"],
    )
    def export_file(campaign_id: str, file: ExportFile, scope: Scope = Depends(caller)) -> Response:
        """The newest texts for another program.

        In the CSV files, a cell that a spreadsheet would run as a formula begins with `'`.
        Take one away to get the text. `calendar.ics` needs a start date (409 without one).
        """
        download = publishing.export(scope, campaign_id, file)
        return Response(
            download.content,
            media_type=download.media_type,
            headers={
                # The name is a slug and a name of ours: letters, digits, hyphens and a dot.
                "Content-Disposition": f'attachment; filename="{download.filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )
