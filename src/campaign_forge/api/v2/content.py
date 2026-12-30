"""The texts of a campaign: reading, editing, checking, restoring and comparing versions."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, Query, status

from ...domain.scope import Scope
from ...services import Platform
from .models import (
    CheckInfo,
    CheckRequest,
    ComparisonInfo,
    ContentDetail,
    EditRequest,
    RestoreRequest,
    VersionInfo,
    check_info,
    comparison_info,
    content_detail,
    version_info,
)


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    campaigns = platform.campaigns
    content_path = "/campaigns/{campaign_id}/content/{content_id}"

    @router.get(content_path, response_model=ContentDetail, tags=["content"])
    def get_content(
        campaign_id: str,
        content_id: str,
        version: int | None = Query(default=None, ge=1, description="Default: the newest."),
        scope: Scope = Depends(caller),
    ) -> ContentDetail:
        return content_detail(campaigns.content(scope, campaign_id, content_id, version))

    @router.get(f"{content_path}/versions", response_model=list[VersionInfo], tags=["content"])
    def list_versions(
        campaign_id: str, content_id: str, scope: Scope = Depends(caller)
    ) -> list[VersionInfo]:
        """Every version, newest first."""
        return [version_info(v) for v in campaigns.versions(scope, campaign_id, content_id)]

    @router.post(
        f"{content_path}/versions",
        response_model=ContentDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["content"],
    )
    def edit(
        campaign_id: str, content_id: str, body: EditRequest, scope: Scope = Depends(caller)
    ) -> ContentDetail:
        """Save your text as a new version.

        It must meet the same contract as generated text (422 `invalid_edit` names every
        problem). If there is a newer version than yours, nothing is saved (409).
        """
        return content_detail(
            campaigns.edit(
                scope,
                campaign_id,
                content_id,
                base=body.base_version,
                data=body.data,
                note=body.note,
            )
        )

    @router.post(f"{content_path}/check", response_model=CheckInfo, tags=["content"])
    def check(
        campaign_id: str, content_id: str, body: CheckRequest, scope: Scope = Depends(caller)
    ) -> CheckInfo:
        """The notes on a text that is not saved, and what would keep it from being saved.

        For an editor, while someone writes. Calls no model and stores nothing.
        """
        return check_info(campaigns.check(scope, campaign_id, content_id, body.data))

    @router.post(
        f"{content_path}/versions/{{number}}/restore",
        response_model=ContentDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["content"],
    )
    def restore(
        campaign_id: str,
        content_id: str,
        number: int,
        body: RestoreRequest,
        scope: Scope = Depends(caller),
    ) -> ContentDetail:
        """Add an old version again as the newest one. No version is lost."""
        return content_detail(
            campaigns.restore(scope, campaign_id, content_id, number=number, base=body.base_version)
        )

    @router.get(f"{content_path}/compare", response_model=ComparisonInfo, tags=["content"])
    def compare(
        campaign_id: str,
        content_id: str,
        old: int = Query(ge=1),
        new: int = Query(ge=1),
        scope: Scope = Depends(caller),
    ) -> ComparisonInfo:
        """What changed between two versions, field by field and word by word."""
        return comparison_info(campaigns.compare(scope, campaign_id, content_id, old=old, new=new))
