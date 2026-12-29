"""The endpoints for approving texts, going live and the log of a campaign (ADR-049)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ...domain.activity import Activity
from ...domain.campaign import CampaignStatus
from ...domain.scope import Scope
from ...services import Platform
from ...services.launch import LaunchView, RuleId
from .models import ContentDetail, content_detail


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApproveRequest(_Request):
    version: int = Field(ge=1, description="The version you read. An older one gets 409.")


class StatusRequest(_Request):
    status: CampaignStatus = Field(description="One of `next` of the launch check.")
    revision: int = Field(ge=1, description="The revision you read. An older one gets 409.")
    check: str | None = Field(
        default=None,
        max_length=64,
        description="To go live: the `digest` of the launch check you read. If the check says "
        "something else by now, this gets 409.",
    )
    reason: str = Field(
        default="", max_length=500, description="Needed to go live with open points."
    )


class LaunchFindingInfo(BaseModel):
    content_id: str
    title: str
    path: str = Field(description="The field in `data`. Empty: the text as a whole.")
    quote: str = Field(description="The words in the field. Empty: the whole field.")
    message: str


class LaunchRuleInfo(BaseModel):
    id: RuleId
    name: str
    status: Literal["passed", "findings", "not_checked"]
    unchecked: str | None = Field(description="Why it could not be checked.")
    findings: list[LaunchFindingInfo]


class LaunchInfo(BaseModel):
    status: CampaignStatus
    revision: int
    next: list[CampaignStatus] = Field(description="What the status can be changed to now.")
    blocked: str | None = Field(description="Why the campaign cannot go live now.")
    digest: str | None = Field(description="Send it to go live. Empty: there is nothing to check.")
    open_points: int
    rules: list[LaunchRuleInfo]
    last_change: Activity | None = Field(
        description="The last change of the status, with its reason."
    )


class ActivityPage(BaseModel):
    entries: list[Activity] = Field(description="Newest first.")
    next: int | None = Field(description="Send it as `before` for the next page.")


def _launch_info(view: LaunchView) -> LaunchInfo:
    check = view.check
    return LaunchInfo(
        status=view.campaign.status,
        revision=view.campaign.revision,
        next=list(view.next),
        blocked=view.blocked,
        digest=check.digest() if check else None,
        open_points=check.open_points if check else 0,
        rules=[
            LaunchRuleInfo(
                id=rule.id,
                name=rule.name,
                status=rule.status,
                unchecked=rule.unchecked,
                findings=[
                    LaunchFindingInfo(
                        content_id=found.text_id,
                        title=found.title,
                        path=found.path,
                        quote=found.quote,
                        message=found.message,
                    )
                    for found in rule.findings
                ],
            )
            for rule in (check.rules if check else ())
        ],
        last_change=view.last_change,
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    launch = platform.launch
    approval = "/campaigns/{campaign_id}/content/{content_id}/approval"

    @router.post(approval, response_model=ContentDetail, tags=["content"])
    def approve(
        campaign_id: str, content_id: str, body: ApproveRequest, scope: Scope = Depends(caller)
    ) -> ContentDetail:
        """Approve the newest version of a text for the current brief. A newer version is
        not approved with it."""
        return content_detail(launch.approve(scope, campaign_id, content_id, version=body.version))

    @router.delete(approval, response_model=ContentDetail, tags=["content"])
    def withdraw_approval(
        campaign_id: str,
        content_id: str,
        version: int = Query(ge=1),
        scope: Scope = Depends(caller),
    ) -> ContentDetail:
        """Take the approval of a version back."""
        return content_detail(launch.withdraw(scope, campaign_id, content_id, version=version))

    @router.get("/campaigns/{campaign_id}/launch", response_model=LaunchInfo, tags=["launch"])
    def get_launch_check(campaign_id: str, scope: Scope = Depends(caller)) -> LaunchInfo:
        """What is still open before the campaign goes live, found by code. No model is called."""
        return _launch_info(launch.view(scope, campaign_id))

    @router.post("/campaigns/{campaign_id}/status", response_model=LaunchInfo, tags=["launch"])
    def change_status(
        campaign_id: str, body: StatusRequest, scope: Scope = Depends(caller)
    ) -> LaunchInfo:
        """Set a campaign to `active`, `completed`, or back.

        The launch check can have open points: then a `reason` is needed, which is kept.
        """
        return _launch_info(
            launch.change(
                scope,
                campaign_id,
                body.status,
                revision=body.revision,
                seen=body.check,
                reason=body.reason,
            )
        )

    @router.get("/campaigns/{campaign_id}/activity", response_model=ActivityPage, tags=["launch"])
    def list_activity(
        campaign_id: str,
        limit: int = Query(default=50, ge=1, le=100),
        before: int | None = Query(default=None, ge=1, description="From `next`."),
        scope: Scope = Depends(caller),
    ) -> ActivityPage:
        """What happened to the campaign, newest first. Entries are never changed."""
        entries, more = platform.reviews.activity(scope, campaign_id, limit=limit, before=before)
        return ActivityPage(entries=entries, next=more)
