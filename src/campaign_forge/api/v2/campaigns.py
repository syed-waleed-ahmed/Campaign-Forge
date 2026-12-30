"""Campaigns: saving them, planning and starting a run, and the export of every text."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from fastapi import APIRouter, Depends, Query, Response, status

from ...domain.campaign import KEEP, CampaignStatus
from ...domain.listing import CampaignQuery, CampaignSort
from ...domain.scope import Scope
from ...services import Platform
from ...services.campaigns import ExportFormat
from ..browser import V2_PREFIX
from . import manage
from .models import (
    CampaignCreate,
    CampaignDetail,
    CampaignList,
    CampaignTypeInfo,
    CampaignUpdate,
    GenerateRequest,
    PlanInfo,
    campaign_detail,
    campaign_summary,
    plan_info,
    type_info,
)


def campaign_view(platform: Platform, scope: Scope, campaign_id: str) -> CampaignDetail:
    """The campaign as it is now: most changes answer with it."""
    return campaign_detail(platform.campaigns.view(scope, campaign_id))


def add_routes(
    router: APIRouter,
    platform: Platform,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
) -> None:
    _add_campaigns(router, platform, caller)
    _add_runs(router, platform, caller, run_starter)
    _add_export(router, platform, caller)


def _add_campaigns(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    campaigns = platform.campaigns
    detail = partial(campaign_view, platform)

    @router.get("/campaign-types", response_model=list[CampaignTypeInfo], tags=["campaigns"])
    def list_types(scope: Scope = Depends(caller)) -> list[CampaignTypeInfo]:
        """The built-in workflows that a campaign can use, and what each one delivers."""
        return [type_info(kind) for kind in campaigns.types()]

    @router.get("/campaigns", response_model=CampaignList, tags=["campaigns"])
    def list_campaigns(
        search: str = Query(
            default="", max_length=200, description="Words that are in the name or the product."
        ),
        campaign_status: CampaignStatus | None = Query(default=None, alias="status"),
        workflow: str | None = Query(default=None, description="A type from /campaign-types."),
        archived: bool = Query(default=False, description="The archived ones instead."),
        sort: CampaignSort = Query(
            default="updated", description="The last change, the name, or the start of work."
        ),
        limit: int = Query(default=50, ge=1, le=100),
        cursor: str | None = Query(default=None, max_length=10_000, description="From `next`."),
        scope: Scope = Depends(caller),
    ) -> CampaignList:
        """Your campaigns, page by page.

        A page also has the campaigns that changed since the page before and that would
        otherwise be missed. So a campaign can come twice, and the later one is right.
        """
        query = CampaignQuery(search, campaign_status, workflow, archived, sort)
        after = manage.decode_position(sort, cursor)
        lines, end = campaigns.page(scope, query, limit=limit, after=after)
        return CampaignList(
            campaigns=[campaign_summary(line) for line in lines],
            next=manage.encode_position(sort, end) if end else None,
        )

    @router.post(
        "/campaigns",
        response_model=CampaignDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["campaigns"],
    )
    def create_campaign(
        body: CampaignCreate, response: Response, scope: Scope = Depends(caller)
    ) -> CampaignDetail:
        """Save a draft. Nothing is generated yet."""
        campaign = campaigns.create(
            scope,
            name=body.name,
            workflow=body.workflow,
            brief=body.brief,
            brand_id=body.brand_id,
            audience=body.audience,
            skip_steps=tuple(dict.fromkeys(body.skip_steps)),
        )
        response.headers["Location"] = f"{V2_PREFIX}campaigns/{campaign.id}"
        return detail(scope, campaign.id)

    @router.get("/campaigns/{campaign_id}", response_model=CampaignDetail, tags=["campaigns"])
    def get_campaign(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignDetail:
        """The brief, the last run and the newest version of every text, without its data."""
        return detail(scope, campaign_id)

    @router.patch("/campaigns/{campaign_id}", response_model=CampaignDetail, tags=["campaigns"])
    def update_campaign(
        campaign_id: str, body: CampaignUpdate, scope: Scope = Depends(caller)
    ) -> CampaignDetail:
        """Change a campaign. Content that depends on what has changed is then `outdated`."""
        campaigns.update(
            scope,
            campaign_id,
            revision=body.revision,
            name=body.name,
            workflow=body.workflow,
            brief=body.brief,
            skip_steps=None if body.skip_steps is None else tuple(dict.fromkeys(body.skip_steps)),
            brand_id=body.brand_id if "brand_id" in body.model_fields_set else KEEP,
            audience=body.audience if "audience" in body.model_fields_set else KEEP,
            dates=body.dates,
        )
        return detail(scope, campaign_id)


def _add_runs(
    router: APIRouter,
    platform: Platform,
    caller: Callable[..., Scope],
    run_starter: Callable[..., Scope],
) -> None:
    campaigns = platform.campaigns
    detail = partial(campaign_view, platform)

    @router.get("/campaigns/{campaign_id}/plan", response_model=PlanInfo, tags=["campaigns"])
    def get_plan(
        campaign_id: str,
        fresh: bool = Query(default=False, description="Take nothing over from earlier runs."),
        only: str | None = Query(
            default=None, max_length=100, description="The name of the one text to write again."
        ),
        scope: Scope = Depends(caller),
    ) -> PlanInfo:
        """What generating would do and use. Needs a complete brief; costs no model call.

        Steps of earlier runs that still hold are `taken_over` and cost nothing.
        """
        revision = campaigns.view(scope, campaign_id).campaign.revision
        plan = campaigns.plan(scope, campaign_id, fresh=fresh, only=only)
        state = platform.status()
        used = next((p for p in platform.providers() if p.name == state.provider), None)
        return plan_info(
            plan,
            revision=revision,
            provider=used.display_name if used else state.provider,
            simulated=state.simulated,
            notice=used.data_use_notice if used and not state.simulated else None,
        )

    @router.post(
        "/campaigns/{campaign_id}/generate",
        response_model=CampaignDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["campaigns"],
    )
    def generate(
        campaign_id: str, body: GenerateRequest, scope: Scope = Depends(run_starter)
    ) -> CampaignDetail:
        """Approve the plan and start the run. Poll the campaign: texts appear as they finish."""
        campaigns.generate(
            scope,
            campaign_id,
            revision=body.revision,
            fresh=body.fresh,
            only=body.only,
            expected_calls=body.expected_calls,
        )
        return detail(scope, campaign_id)

    @router.post(
        "/campaigns/{campaign_id}/resume",
        response_model=CampaignDetail,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["campaigns"],
    )
    def resume(campaign_id: str, scope: Scope = Depends(run_starter)) -> CampaignDetail:
        """Continue a paused, failed or interrupted run. Finished steps are not repeated."""
        campaigns.resume(scope, campaign_id)
        return detail(scope, campaign_id)

    @router.post(
        "/campaigns/{campaign_id}/cancel", response_model=CampaignDetail, tags=["campaigns"]
    )
    def cancel(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignDetail:
        """Stop the run at its next safe point. Finished texts stay."""
        campaigns.cancel(scope, campaign_id)
        return detail(scope, campaign_id)


def _add_export(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    @router.get(
        "/campaigns/{campaign_id}/export",
        response_class=Response,
        responses={200: {"description": "The file, as a download.", "content": {"text/plain": {}}}},
        tags=["campaigns"],
    )
    def export(
        campaign_id: str,
        format: ExportFormat = Query(default="md"),
        scope: Scope = Depends(caller),
    ) -> Response:
        """The brief and the newest version of every text as Markdown, HTML or JSON."""
        file = platform.campaigns.export(scope, campaign_id, format)
        return Response(
            file.text,
            media_type=file.media_type,
            headers={
                # The name is a slug: letters, digits and hyphens only.
                "Content-Disposition": f'attachment; filename="{file.filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )
