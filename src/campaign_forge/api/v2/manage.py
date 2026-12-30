"""The endpoints that keep order among campaigns, and the pages of their table (ADR-054)."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.campaign import CampaignName
from ...domain.listing import CampaignSort, Position
from ...domain.scope import Scope
from ...services import Platform
from ...services.manage import AttentionReason
from ..browser import V2_PREFIX
from ..errors import ApiError
from .models import CampaignDetail, campaign_detail


class DuplicateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CampaignName | None = Field(default=None, description="Default: the name and `(copy)`.")
    texts: bool = Field(default=False, description="Take the newest version of every text along.")


class CampaignExtentInfo(BaseModel):
    """What belongs to a campaign, and goes with it when it is deleted."""

    texts: int
    versions: int
    runs: int
    imports: int = Field(description="Imported files with results.")
    messages: int = Field(description="Messages to the assistant.")


class AttentionInfo(BaseModel):
    """A campaign that waits for you, and the most urgent reason."""

    campaign_id: str
    name: str
    reason: AttentionReason = Field(
        description="`outdated`: texts were written with an older brief, brand or source."
    )
    detail: str | None = Field(description="What the run says about it.")
    outdated: int = Field(description="How many texts were written with older settings.")
    since: datetime


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    manager = platform.manager
    path = "/campaigns/{campaign_id}"

    @router.get("/attention", response_model=list[AttentionInfo], tags=["campaigns"])
    def get_attention(scope: Scope = Depends(caller)) -> list[AttentionInfo]:
        """Campaigns that wait for you, the most urgent first. Archived ones are left out."""
        return [
            AttentionInfo(
                campaign_id=entry.campaign.id,
                name=entry.campaign.name,
                reason=entry.reason,
                detail=entry.detail,
                outdated=entry.outdated,
                since=entry.since,
            )
            for entry in manager.attention(scope)
        ]

    @router.post(
        f"{path}/duplicate",
        response_model=CampaignDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["campaigns"],
    )
    def duplicate(
        campaign_id: str, body: DuplicateRequest, response: Response, scope: Scope = Depends(caller)
    ) -> CampaignDetail:
        """A new draft with the same settings. It shares nothing with the original."""
        copy = manager.duplicate(scope, campaign_id, name=body.name, texts=body.texts)
        response.headers["Location"] = f"{V2_PREFIX}campaigns/{copy.id}"
        return campaign_detail(platform.campaigns.view(scope, copy.id))

    @router.post(f"{path}/archive", response_model=CampaignDetail, tags=["campaigns"])
    def archive(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignDetail:
        """Hide the campaign from the table. It keeps working, and nothing is deleted."""
        manager.set_archived(scope, campaign_id, True)
        return campaign_detail(platform.campaigns.view(scope, campaign_id))

    @router.post(f"{path}/unarchive", response_model=CampaignDetail, tags=["campaigns"])
    def unarchive(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignDetail:
        """Show an archived campaign in the table again."""
        manager.set_archived(scope, campaign_id, False)
        return campaign_detail(platform.campaigns.view(scope, campaign_id))

    @router.get(f"{path}/extent", response_model=CampaignExtentInfo, tags=["campaigns"])
    def get_extent(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignExtentInfo:
        """What deleting the campaign would remove."""
        return CampaignExtentInfo.model_validate(
            manager.extent(scope, campaign_id), from_attributes=True
        )

    @router.delete(path, status_code=status.HTTP_204_NO_CONTENT, tags=["campaigns"])
    def delete(campaign_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete the campaign for good: its brief, its texts with every version, and the
        records of its runs. Not possible while a run is active (409)."""
        manager.delete(scope, campaign_id)


def encode_position(sort: CampaignSort, position: Position) -> str:
    values = [sort, position.value, position.id, position.seen]
    return base64.urlsafe_b64encode(json.dumps(values, ensure_ascii=False).encode()).decode()


def decode_position(sort: CampaignSort, cursor: str | None) -> Position | None:
    """The end of the page before. A cursor fits only the order it was made for."""
    if cursor is None:
        return None
    try:
        made_for, value, campaign_id, seen = json.loads(base64.urlsafe_b64decode(cursor))
        if made_for != sort:
            raise ValueError
    except (binascii.Error, ValueError, TypeError):
        raise ApiError(422, "invalid_request", "The cursor is not valid here.") from None
    return Position(str(value), str(campaign_id), str(seen))
