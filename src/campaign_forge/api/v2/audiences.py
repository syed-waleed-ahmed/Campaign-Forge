"""The endpoints for saved audiences (ADR-055)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.audience import AudienceProfile, AudienceText
from ...domain.scope import Scope
from ...services import Platform
from ...services.audiences import AudienceEntry
from ..browser import V2_PREFIX


class AudienceInfo(BaseModel):
    id: str
    revision: int = Field(description="Send it back with a change.")
    profile: AudienceProfile
    brief_text: str = Field(description="The audience as the brief of a campaign takes it over.")
    campaigns: int = Field(description="How many campaigns started from it.")
    updated_at: datetime


class AudienceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: AudienceText
    from_campaign: str | None = Field(
        default=None,
        max_length=64,
        description="The campaign whose `audience-draft` you used. A persona that you did not "
        "change keeps its author.",
    )


class AudienceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1, description="The revision you edited. An older one gets 409.")
    profile: AudienceText = Field(description="The whole audience, as changed by you.")


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    audiences = platform.audiences

    @router.get("/audiences", response_model=list[AudienceInfo], tags=["audiences"])
    def list_audiences(scope: Scope = Depends(caller)) -> list[AudienceInfo]:
        """Your saved audiences, by name."""
        return [audience_info(entry) for entry in audiences.all(scope)]

    @router.post(
        "/audiences",
        response_model=AudienceInfo,
        status_code=status.HTTP_201_CREATED,
        tags=["audiences"],
    )
    def create_audience(
        body: AudienceCreate, response: Response, scope: Scope = Depends(caller)
    ) -> AudienceInfo:
        """Save a new audience. If there is one with this name, nothing is saved (409)."""
        entry = audiences.create(scope, body.profile, campaign_id=body.from_campaign)
        response.headers["Location"] = f"{V2_PREFIX}audiences/{entry.audience.id}"
        return audience_info(entry)

    @router.get("/audiences/{audience_id}", response_model=AudienceInfo, tags=["audiences"])
    def get_audience(audience_id: str, scope: Scope = Depends(caller)) -> AudienceInfo:
        return audience_info(audiences.get(scope, audience_id))

    @router.put("/audiences/{audience_id}", response_model=AudienceInfo, tags=["audiences"])
    def update_audience(
        audience_id: str, body: AudienceUpdate, scope: Scope = Depends(caller)
    ) -> AudienceInfo:
        """Replace an audience. No campaign changes: each one keeps the text it took over."""
        return audience_info(
            audiences.change(scope, audience_id, body.profile, revision=body.revision)
        )

    @router.delete(
        "/audiences/{audience_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["audiences"]
    )
    def delete_audience(audience_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete an audience. The campaigns that started from it keep their text."""
        audiences.delete(scope, audience_id)

    @router.get(
        "/campaigns/{campaign_id}/audience-draft",
        response_model=AudienceProfile,
        tags=["audiences"],
    )
    def get_audience_draft(campaign_id: str, scope: Scope = Depends(caller)) -> AudienceProfile:
        """An audience from the brief and the personas of the last run. It is not saved."""
        return audiences.draft(scope, campaign_id)


def audience_info(entry: AudienceEntry) -> AudienceInfo:
    audience = entry.audience
    return AudienceInfo(
        id=audience.id,
        revision=audience.revision,
        profile=audience.profile,
        brief_text=audience.profile.brief_text(),
        campaigns=entry.campaigns,
        updated_at=audience.updated_at,
    )
