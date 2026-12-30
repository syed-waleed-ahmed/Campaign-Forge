"""The routes of ``/api/v1``: agents, workflows and single runs. Each one calls the platform."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, Security, status
from fastapi.security import APIKeyHeader

from .. import __version__
from ..config import Settings
from ..domain.scope import Scope
from ..orchestration.definition import WorkflowDefinition
from ..security.limits import SlidingWindowLimiter
from ..services import Platform
from .errors import ApiError, enforce
from .gate import API_KEY_HEADER
from .models import (
    API_PREFIX,
    AgentDetail,
    AgentView,
    ApprovalRequest,
    CampaignRequest,
    CampaignView,
    ErrorResponse,
    ExecutionSummary,
    ExecutionView,
    ProviderView,
    RunRequest,
    SystemStatus,
    WorkflowDetail,
    WorkflowView,
    agent_detail,
    agent_view,
    campaign_view,
    execution_summary,
    execution_view,
    provider_view,
    workflow_detail,
    workflow_view,
)

# Explicit descriptions keep the schema identical on every Python version (3.13
# renamed the 422 reason phrase, which FastAPI would otherwise copy).
_ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse, "description": description}
    for code, description in {
        400: "Bad request",
        401: "Missing or invalid API key",
        404: "Not found (including resources owned by another key)",
        409: "Conflict with the run's state",
        413: "The request body is too large",
        422: "Invalid request, edit or workflow definition",
        429: "Rate limited",
        503: "At capacity",
    }.items()
}
_API_KEY = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)

#: A dependency that gives the tenant of a request.
Caller = Callable[..., Scope]


def caller(request: Request, _: str | None = Security(_API_KEY)) -> Scope:
    """The tenant that :class:`RequestGate` found; the header is named for the schema."""
    tenant = getattr(request.state, "tenant", None)
    if not isinstance(tenant, Scope):
        raise ApiError(401, "unauthorized", f"Missing or invalid {API_KEY_HEADER} header.")
    return tenant


def create_v1_router(
    platform: Platform, settings: Settings, run_starts: SlidingWindowLimiter
) -> APIRouter:
    """The router. ``run_starts`` is the limit that ``/api/v2`` counts on too."""
    router = APIRouter(prefix=API_PREFIX, responses=_ERRORS)

    def run_starter(scope: Scope = Depends(caller)) -> Scope:
        enforce(run_starts, scope.user_id, "run starts")
        return scope

    _add_agents(router, platform)
    _add_campaigns(router, platform, run_starter)
    _add_workflows(router, platform, run_starter)
    _add_executions(router, platform, run_starter)
    _add_system(router, platform, settings)
    return router


def _add_agents(router: APIRouter, platform: Platform) -> None:
    @router.get("/agents", response_model=list[AgentView], tags=["agents"])
    def list_agents(scope: Scope = Depends(caller)) -> list[AgentView]:
        return [
            agent_view(spec, enabled=platform.agent_enabled(spec.id)) for spec in platform.agents()
        ]

    @router.get("/agents/{agent_id}", response_model=AgentDetail, tags=["agents"])
    def get_agent(agent_id: str, scope: Scope = Depends(caller)) -> AgentDetail:
        spec = platform.agent(agent_id)
        return agent_detail(spec, enabled=platform.agent_enabled(spec.id))


def _add_campaigns(router: APIRouter, platform: Platform, run_starter: Caller) -> None:
    @router.post(
        "/campaigns",
        response_model=CampaignView,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["campaigns"],
    )
    def create_campaign(
        body: CampaignRequest, response: Response, scope: Scope = Depends(run_starter)
    ) -> CampaignView:
        """Start a campaign (a built-in workflow on a brief). Poll the returned execution."""
        run_id = platform.start_campaign(scope, body.workflow, body.inputs(), body.options())
        response.headers["Location"] = f"{API_PREFIX}/campaigns/{run_id}"
        return campaign_view(platform.execution(scope, run_id))

    @router.get("/campaigns/{campaign_id}", response_model=CampaignView, tags=["campaigns"])
    def get_campaign(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignView:
        return campaign_view(platform.execution(scope, campaign_id))


def _add_workflows(router: APIRouter, platform: Platform, run_starter: Caller) -> None:
    @router.get("/workflows", response_model=list[WorkflowView], tags=["workflows"])
    def list_workflows(response: Response, scope: Scope = Depends(caller)) -> list[WorkflowView]:
        """The built-in workflows and your own.

        A workflow of yours can stop being valid, for example when a plugin is removed. It is
        then not listed. The header `X-Invalid-Workflows` has the ids of such workflows, and
        `GET /workflows/{id}` says what is wrong.
        """
        if invalid := platform.workflows.invalid(scope):
            response.headers["X-Invalid-Workflows"] = ", ".join(invalid)
        return [workflow_view(entry) for entry in platform.list_workflows(scope)]

    @router.post(
        "/workflows",
        response_model=WorkflowDetail,
        status_code=status.HTTP_201_CREATED,
        tags=["workflows"],
    )
    def create_workflow(
        definition: WorkflowDefinition, response: Response, scope: Scope = Depends(caller)
    ) -> WorkflowDetail:
        """Store a custom workflow for this key, validated against the agent registry.

        One of yours with the same id is replaced.
        """
        entry = platform.save_workflow(scope, definition)
        response.headers["Location"] = f"{API_PREFIX}/workflows/{definition.id}"
        return workflow_detail(entry)

    @router.get("/workflows/{workflow_id}", response_model=WorkflowDetail, tags=["workflows"])
    def get_workflow(workflow_id: str, scope: Scope = Depends(caller)) -> WorkflowDetail:
        return workflow_detail(platform.workflow(scope, workflow_id))

    @router.delete(
        "/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["workflows"]
    )
    def delete_workflow(workflow_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete a workflow of yours. Its runs stay."""
        platform.workflows.delete(scope, workflow_id)

    @router.post(
        "/workflows/{workflow_id}/run",
        response_model=ExecutionView,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["workflows"],
    )
    def run_workflow(
        workflow_id: str,
        body: RunRequest,
        response: Response,
        scope: Scope = Depends(run_starter),
    ) -> ExecutionView:
        run_id = platform.run_workflow(scope, workflow_id, body.inputs(), body.options())
        response.headers["Location"] = f"{API_PREFIX}/executions/{run_id}"
        return execution_view(platform.execution(scope, run_id))


def _add_executions(router: APIRouter, platform: Platform, run_starter: Caller) -> None:
    @router.get("/executions", response_model=list[ExecutionSummary], tags=["executions"])
    def list_executions(
        response: Response,
        limit: int | None = Query(default=None, ge=1, le=500, description="Default: all."),
        offset: int = Query(default=0, ge=0, description="How many of the newest to skip."),
        scope: Scope = Depends(caller),
    ) -> list[ExecutionSummary]:
        """Your runs, newest first.

        The header `X-Total-Count` has the number of stored runs. `X-Unreadable-Count` is
        there when some of them cannot be read; those are counted, but not listed.
        """
        page = platform.executions(scope, limit=limit, offset=offset)
        response.headers["X-Total-Count"] = str(page.total)
        if page.unreadable:
            response.headers["X-Unreadable-Count"] = str(len(page.unreadable))
        return [execution_summary(run) for run in page.runs]

    @router.get("/executions/{execution_id}", response_model=ExecutionView, tags=["executions"])
    def get_execution(execution_id: str, scope: Scope = Depends(caller)) -> ExecutionView:
        return execution_view(platform.execution(scope, execution_id))

    @router.post(
        "/executions/{execution_id}/resume",
        response_model=ExecutionView,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["executions"],
    )
    def resume_execution(execution_id: str, scope: Scope = Depends(run_starter)) -> ExecutionView:
        """Continue a paused, failed or interrupted run from its checkpoint."""
        platform.resume(scope, execution_id)
        return execution_view(platform.execution(scope, execution_id))

    @router.post(
        "/executions/{execution_id}/cancel", response_model=ExecutionView, tags=["executions"]
    )
    def cancel_execution(execution_id: str, scope: Scope = Depends(caller)) -> ExecutionView:
        platform.cancel(scope, execution_id)
        return execution_view(platform.execution(scope, execution_id))

    @router.post(
        "/executions/{execution_id}/approve",
        response_model=ExecutionView,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["executions"],
    )
    def approve_step(
        execution_id: str, body: ApprovalRequest, scope: Scope = Depends(run_starter)
    ) -> ExecutionView:
        """Approve, edit and approve, or reject (which cancels the run) a waiting step.

        The deliverable is in `awaiting_approval` of the execution. An edit that breaks its
        contract is refused with 422 `invalid_edit`, and the run keeps waiting.
        """
        platform.approve(
            scope,
            execution_id,
            body.step_id,
            approved=body.approved,
            comment=body.comment,
            edited_data=body.edited_data,
        )
        return execution_view(platform.execution(scope, execution_id))


def _add_system(router: APIRouter, platform: Platform, settings: Settings) -> None:
    @router.get("/providers", response_model=list[ProviderView], tags=["system"])
    def list_providers(scope: Scope = Depends(caller)) -> list[ProviderView]:
        """Supported providers. Keys appear only as configured or not."""
        return [provider_view(info) for info in platform.providers()]

    @router.get("/system/status", response_model=SystemStatus, tags=["system"])
    def system_status(scope: Scope = Depends(caller)) -> SystemStatus:
        return SystemStatus(
            version=__version__,
            auth="api_key",
            keys_configured=len(set(settings.api_key_values)),
            rate_limit_per_minute=settings.api_rate_limit,
            run_limit_per_minute=settings.api_run_limit,
            **asdict(platform.status()),
        )
