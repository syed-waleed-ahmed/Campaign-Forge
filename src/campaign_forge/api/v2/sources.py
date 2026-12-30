"""The endpoints of a campaign's sources: texts that its research reads (ADR-071)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.campaign_sources import (
    MAX_SOURCE_URL_CHARS,
    SourceDraft,
    SourceText,
    SourceTitle,
)
from ...domain.scope import Scope
from ...domain.sources import MAX_SOURCES
from ...services import Platform
from ...services.sources import SourcesView


class SourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: SourceTitle = Field(description="What it is: `Interview with a customer`.")
    text: SourceText = Field(description="The text itself. Research reads it as data.")
    url: str = Field(
        default="",
        max_length=MAX_SOURCE_URL_CHARS,
        description="The page it is from, as a note. The server never opens it.",
    )
    dated: date | None = Field(default=None, description="The day the text is from.")


class SourceUpdate(SourceCreate):
    """The whole source as it should be."""

    revision: int = Field(ge=1, description="The revision you read. An older one gets 409.")


class CampaignSourceInfo(BaseModel):
    id: str
    title: str
    text: str
    url: str
    dated: date | None
    characters: int
    read_characters: int = Field(
        description="How many of them, from the start, one request to a model has. The other "
        "characters are cut."
    )
    revision: int
    updated_at: datetime


class SourcesInfo(BaseModel):
    campaign_revision: int = Field(
        description="A change of a source is a change of the campaign: it raises this number."
    )
    sources: list[CampaignSourceInfo]
    max_sources: int
    read_by: list[str] = Field(description="The steps of this campaign type that read them.")
    read_limit: int = Field(
        description="How many bytes of UTF-8 all sources together have in one request: a character "
        "of English is one, one of Japanese three. A title with its date counts, and so does "
        "what is read of an address. Short texts are read whole, and long ones share the rest."
    )
    read_url_limit: int = Field(
        description="How many characters of an address one request has, from its start. 0: the "
        "steps of this campaign type do not read the address."
    )


def _info(view: SourcesView) -> SourcesInfo:
    return SourcesInfo(
        campaign_revision=view.campaign.revision,
        sources=[
            CampaignSourceInfo(
                id=line.source.id,
                title=line.source.title,
                text=line.source.text,
                url=line.source.url,
                dated=line.source.dated,
                characters=len(line.source.text),
                read_characters=line.read,
                revision=line.source.revision,
                updated_at=line.source.updated_at,
            )
            for line in view.lines
        ],
        max_sources=MAX_SOURCES,
        read_by=list(view.readers),
        read_limit=view.limit,
        read_url_limit=view.address_limit,
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    sources = platform.sources
    path = "/campaigns/{campaign_id}/sources"

    @router.get(path, response_model=SourcesInfo, tags=["sources"])
    def get_sources(campaign_id: str, scope: Scope = Depends(caller)) -> SourcesInfo:
        """The texts that you gave to the research of the campaign, and how much of each one it
        reads."""
        return _info(sources.view(scope, campaign_id))

    @router.post(
        path, response_model=SourcesInfo, status_code=status.HTTP_201_CREATED, tags=["sources"]
    )
    def add_source(
        campaign_id: str, body: SourceCreate, scope: Scope = Depends(caller)
    ) -> SourcesInfo:
        """Add a source. The steps that read sources, and what depends on them, run again with
        the next run. An address that is none gets 422 `invalid_address`. A text that the
        campaign has already from the same place gets 409: that is the same address, or the
        same title where there is no address."""
        sources.add(scope, campaign_id, SourceDraft(**body.model_dump()))
        return _info(sources.view(scope, campaign_id))

    @router.put(f"{path}/{{source_id}}", response_model=SourcesInfo, tags=["sources"])
    def update_source(
        campaign_id: str, source_id: str, body: SourceUpdate, scope: Scope = Depends(caller)
    ) -> SourcesInfo:
        """Change a source. A text that another source of the campaign has from the same place
        gets 409, like an older revision."""
        draft = SourceDraft(**body.model_dump(exclude={"revision"}))
        sources.update(scope, campaign_id, source_id, draft, revision=body.revision)
        return _info(sources.view(scope, campaign_id))

    @router.delete(f"{path}/{{source_id}}", response_model=SourcesInfo, tags=["sources"])
    def remove_source(
        campaign_id: str,
        source_id: str,
        revision: int = Query(ge=1, description="The revision you read."),
        scope: Scope = Depends(caller),
    ) -> SourcesInfo:
        """Remove a source. A run that read it keeps its copy until you delete the campaign."""
        sources.remove(scope, campaign_id, source_id, revision=revision)
        return _info(sources.view(scope, campaign_id))
