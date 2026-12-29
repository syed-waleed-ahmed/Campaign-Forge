"""The routes of ``/api/v2``. Each one maps a request to one call of the service layer."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, Security, status
from fastapi.security import APIKeyCookie, APIKeyHeader

from ... import __version__
from ...domain.campaign import KEEP, CampaignStatus
from ...domain.listing import CampaignQuery, CampaignSort
from ...domain.scope import Scope
from ...security.limits import SlidingWindowLimiter
from ...services import Platform
from ...services.campaigns import ExportFormat
from ...services.sessions import SESSION_LIFETIME
from ..browser import SESSION_COOKIE, V2_PREFIX, came_over_https, session_token
from ..errors import ApiError, enforce
from ..models import ErrorResponse
from . import (
    audiences,
    brand_check,
    brands,
    brief,
    facts,
    launch,
    learning,
    manage,
    progress,
    publishing,
    results,
)
from .assistant import add_assistant_routes
from .models import (
    CampaignCreate,
    CampaignDetail,
    CampaignList,
    CampaignTypeInfo,
    CampaignUpdate,
    CheckInfo,
    CheckRequest,
    ComparisonInfo,
    ContentDetail,
    EditRequest,
    GenerateRequest,
    PlanInfo,
    RestoreRequest,
    SessionInfo,
    VersionInfo,
    campaign_detail,
    campaign_summary,
    check_info,
    comparison_info,
    content_detail,
    plan_info,
    type_info,
    version_info,
)
from .refine import add_refine_routes
from .runs import add_run_routes
from .settings import add_settings_routes
from .strategy import add_strategy_routes
from .webhooks import add_webhook_routes

_PREFIX = V2_PREFIX.rstrip("/")
_ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse, "description": description}
    for code, description in {
        400: "Bad request",
        401: "Not signed in, or a missing or invalid API key",
        403: "A change with the session cookie needs the X-CF-Client header",
        404: "Not found (including what belongs to someone else)",
        409: "Changed since you read it, or not possible in its state. Nothing was saved",
        413: "The request body is too large",
        422: "Invalid request, incomplete brief, invalid edit or unreadable file",
        429: "Rate limited",
        503: "At capacity",
    }.items()
}
# Both only name the credentials for the schema: the gate has checked them already.
_API_KEY = APIKeyHeader(name="X-API-Key", auto_error=False)
_COOKIE = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)


def caller(
    request: Request, _key: str | None = Security(_API_KEY), _cookie: str | None = Security(_COOKIE)
) -> Scope:
    """The tenant that :class:`~campaign_forge.api.gate.RequestGate` found."""
    tenant = getattr(request.state, "tenant", None)
    if not isinstance(tenant, Scope):
        raise ApiError(401, "unauthorized", "Sign in first, or send an API key.")
    return tenant


def create_router(platform: Platform, run_starts: SlidingWindowLimiter) -> APIRouter:
    """The router. ``run_starts`` is the limit that ``/api/v1`` counts on too."""
    router = APIRouter(prefix=_PREFIX, responses=_ERRORS)
    campaigns = platform.campaigns

    def run_starter(scope: Scope = Depends(caller)) -> Scope:
        enforce(run_starts, scope.user_id, "run starts")
        return scope

    def detail(scope: Scope, campaign_id: str) -> CampaignDetail:
        return campaign_detail(campaigns.view(scope, campaign_id))

    def session_info(request: Request, scope: Scope) -> SessionInfo:
        token = session_token(request.headers)
        session = platform.sessions.find(token) if token else None
        state = platform.status()
        return SessionInfo(
            user="local" if scope == Scope.local() else "api_key",
            expires_at=session.expires_at if session and session.scope == scope else None,
            provider=state.provider,
            simulated=state.simulated,
            version=__version__,
        )

    # ------------------------------------------------------------------ #
    # Sessions
    # ------------------------------------------------------------------ #
    @router.post("/session", response_model=SessionInfo, tags=["session"])
    def sign_in(
        request: Request, response: Response, scope: Scope = Depends(caller)
    ) -> SessionInfo:
        """Open a browser session for the API key in `X-API-Key`.

        The answer sets an HttpOnly cookie that works for `/api/v2` only. Requests that
        change something also need the header `X-CF-Client` when they use the cookie.
        """
        token, session = platform.sessions.open(scope)
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=int(SESSION_LIFETIME.total_seconds()),
            path=_PREFIX,
            secure=came_over_https(request),
            httponly=True,
            samesite="strict",
        )
        return session_info(request, scope).model_copy(update={"expires_at": session.expires_at})

    @router.get("/session", response_model=SessionInfo, tags=["session"])
    def get_session(request: Request, scope: Scope = Depends(caller)) -> SessionInfo:
        return session_info(request, scope)

    @router.delete("/session", status_code=status.HTTP_204_NO_CONTENT, tags=["session"])
    def sign_out(request: Request, response: Response, scope: Scope = Depends(caller)) -> None:
        """End the session of the cookie. Other browsers stay signed in."""
        if token := session_token(request.headers):
            platform.sessions.close(token)
        response.delete_cookie(SESSION_COOKIE, path=_PREFIX, httponly=True, samesite="strict")

    # ------------------------------------------------------------------ #
    # Campaigns
    # ------------------------------------------------------------------ #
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
        )
        response.headers["Location"] = f"{_PREFIX}/campaigns/{campaign.id}"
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
        file = campaigns.export(scope, campaign_id, format)
        return Response(
            file.text,
            media_type=file.media_type,
            headers={
                # The name is a slug: letters, digits and hyphens only.
                "Content-Disposition": f'attachment; filename="{file.filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------ #
    # Content
    # ------------------------------------------------------------------ #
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

    brief.add_routes(router, caller)
    facts.add_routes(router, platform, caller)
    launch.add_routes(router, platform, caller)
    learning.add_routes(router, platform, caller)
    add_refine_routes(
        router, platform.refine, caller=caller, run_starter=run_starter, detail=detail
    )
    add_assistant_routes(
        router, platform.assistant, caller=caller, run_starter=run_starter, detail=detail
    )
    progress.add_routes(router, platform, caller)
    manage.add_routes(router, platform, caller)
    audiences.add_routes(router, platform, caller)
    brands.add_routes(router, platform, caller, run_starter)
    brand_check.add_routes(router, platform, caller, run_starter)
    results.add_routes(router, platform, caller)
    publishing.add_routes(router, platform, caller)
    add_run_routes(router, platform, caller, run_starter)
    add_strategy_routes(router, platform, caller)
    add_settings_routes(router, platform, caller)
    add_webhook_routes(router, platform, caller)
    return router
