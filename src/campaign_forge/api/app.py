"""The HTTP API (``[api]`` extra): a thin mapping over :class:`~campaign_forge.services.Platform`.

Run it with ``uvicorn campaign_forge.api.app:create_app --factory`` or
``python -m campaign_forge.api``. See docs/API.md and the OpenAPI schema in
docs/openapi.json.

* **Authentication.** Every ``/api/v1`` endpoint needs an ``X-API-Key`` header
  matching one of ``CF_API_KEYS``. With no keys configured, they answer 401: the
  API is closed by default. ``/health`` is open.
  The key is checked before the body is read, and a client that sends ten wrong keys in
  a minute has to wait (:mod:`~campaign_forge.api.gate`).
* **Tenancy.** Each key is its own scope, so clients never see each other's runs
  or workflows.
* **Limits.** The size of a body, requests per minute and run starts per minute per key,
  plus a cap on background runs executing at once. A limited request gets 429 (503 when the
  server is at capacity) with ``Retry-After``.
* **Errors.** One JSON shape: ``{"error": {"type", "message", "details", "request_id"}}``.
  Messages are redacted, and unexpected errors return a generic 500.
* **Request ids.** Every answer has an ``X-Request-ID`` header, and the log lines of the
  request have the same id (:mod:`~campaign_forge.api.request_log`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..config import Settings
from ..domain.scope import Scope
from ..exceptions import (
    CampaignForgeError,
    CapacityError,
    ConfigurationError,
    ConflictError,
    IncompleteBriefError,
    InvalidAddressError,
    InvalidEditError,
    NotFoundError,
    ProviderNotAllowedError,
    RunStateError,
    RunStoreError,
    StorageError,
    UnclearDatesFileError,
    UnreadableFileError,
    WorkflowValidationError,
)
from ..logging_config import get_logger
from ..orchestration.definition import WorkflowDefinition
from ..security.limits import SlidingWindowLimiter
from ..security.redaction import redact
from ..services import LoginLinks, Platform
from .browser import BrowserAccess
from .docs import add_docs
from .errors import ApiError, enforce
from .gate import API_KEY_HEADER, RequestGate, check_keys, scope_for
from .headers import DEFAULT_HEADERS, SecurityHeaders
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
    Health,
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
from .request_log import REQUEST_ID_HEADER, RequestIds, configure_server_logs, request_id
from .v2 import create_router
from .web import WEB_ROOT, add_web_app

_CAPACITY_RETRY_S = 30
_ERROR_DESCRIPTIONS = {
    400: "Bad request",
    401: "Missing or invalid API key",
    404: "Not found (including resources owned by another key)",
    409: "Conflict with the run's state",
    413: "The request body is too large",
    422: "Invalid request, edit or workflow definition",
    429: "Rate limited",
    503: "At capacity",
}

_log = get_logger("api")


def _status_for(exc: CampaignForgeError) -> tuple[int, str]:
    if isinstance(exc, NotFoundError):
        return status.HTTP_404_NOT_FOUND, "not_found"
    if isinstance(exc, WorkflowValidationError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_workflow"
    if isinstance(exc, InvalidEditError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_edit"
    if isinstance(exc, IncompleteBriefError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "incomplete_brief"
    if isinstance(exc, UnclearDatesFileError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "ambiguous_dates"
    if isinstance(exc, UnreadableFileError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "unreadable_file"
    if isinstance(exc, InvalidAddressError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_address"
    if isinstance(exc, ProviderNotAllowedError):
        return status.HTTP_403_FORBIDDEN, "provider_not_allowed"
    if isinstance(exc, ConfigurationError):
        return status.HTTP_400_BAD_REQUEST, "bad_request"
    if isinstance(exc, (RunStateError, ConflictError)):
        return status.HTTP_409_CONFLICT, "conflict"
    if isinstance(exc, CapacityError):
        return status.HTTP_503_SERVICE_UNAVAILABLE, "at_capacity"
    if isinstance(exc, RunStoreError):
        return status.HTTP_500_INTERNAL_SERVER_ERROR, "unreadable_run"
    if isinstance(exc, StorageError):
        return status.HTTP_500_INTERNAL_SERVER_ERROR, "storage_error"
    return status.HTTP_400_BAD_REQUEST, "error"


def create_app(
    settings: Settings | None = None,
    *,
    platform: Platform | None = None,
    links: LoginLinks | None = None,
    web_root: Path = WEB_ROOT,
) -> FastAPI:
    """Build the API. Tests pass their own ``platform``; production builds one from settings.

    ``links`` signs the local user in without a key: only for a server that nobody else can
    reach (``campaign-forge serve``). The web app is served if ``web_root`` has a build of it.

    Raises:
        ConfigurationError: if a key in ``CF_API_KEYS`` is too short.
    """
    if settings is None:  # started by uvicorn: this is the whole application
        settings = Settings()
        configure_server_logs(settings)
    check_keys(settings.api_key_values)  # before the platform opens its databases
    platform = platform or Platform(settings)
    secrets = settings.secret_values()
    scopes = {key: scope_for(key) for key in settings.api_key_values}
    requests = SlidingWindowLimiter(settings.api_rate_limit)
    run_starts = SlidingWindowLimiter(settings.api_run_limit)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not scopes and links is None:
            _log.warning("CF_API_KEYS is not set: every /api/v1 endpoint will answer 401.")
        platform.webhooks.start()
        yield
        platform.close()

    app = FastAPI(
        title="Campaign Forge API",
        version=__version__,
        description=(
            "Multi-agent marketing workflows over HTTP. Send `X-API-Key` with every request. "
            "Runs execute in the background: start one, then poll it. `/api/v1` starts and "
            "controls single runs. `/api/v2` keeps campaigns with the versions of their content, "
            "and also accepts the session cookie of the web app."
        ),
        lifespan=lifespan,
        docs_url=None,  # add_docs
        redoc_url=None,
    )
    app.state.platform = platform

    def render(exc: ApiError) -> JSONResponse:
        body = ErrorResponse.model_validate(
            {
                "error": {
                    "type": exc.error_type,
                    "message": redact(exc.message, secrets),
                    "details": [redact(d, secrets) for d in exc.details],
                    "request_id": request_id(),
                }
            }
        )
        headers = {REQUEST_ID_HEADER: request_id() or "", **exc.headers}
        return JSONResponse(body.model_dump(), status_code=exc.status_code, headers=headers)

    app.add_middleware(
        RequestGate,
        tenants=scopes,
        requests=requests,
        max_body_bytes=settings.api_max_body_bytes,
        render=render,
        browser=BrowserAccess(platform.sessions, tenants=scopes.values(), links=links),
    )
    app.add_middleware(SecurityHeaders)
    # The last one added is the outermost, so the answers of the gate have an id too.
    app.add_middleware(RequestIds, log_requests=settings.log_format == "json")

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return render(exc)

    @app.exception_handler(CampaignForgeError)
    async def _domain_error(request: Request, exc: CampaignForgeError) -> JSONResponse:
        code, kind = _status_for(exc)
        details: list[str] = []
        if isinstance(exc, (WorkflowValidationError, InvalidEditError, IncompleteBriefError)):
            details = list(exc.problems)
        if isinstance(exc, UnclearDatesFileError):
            details = [exc.example]
        headers = {"Retry-After": str(_CAPACITY_RETRY_S)} if isinstance(exc, CapacityError) else {}
        return render(ApiError(code, kind, str(exc), details=details, headers=headers))

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', 'invalid')}"
            for e in exc.errors()
        ]
        invalid = ApiError(422, "invalid_request", "The request is not valid.", details=details)
        return render(invalid)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        kind = "not_found" if exc.status_code == 404 else "http_error"
        return render(ApiError(exc.status_code, kind, str(exc.detail)))

    @app.exception_handler(UnicodeEncodeError)
    @app.exception_handler(OverflowError)
    @app.exception_handler(RecursionError)
    async def _unusable(request: Request, exc: Exception) -> JSONResponse:
        """JSON can say half of an emoji, a number of 30 digits, and a list in 1,000 lists."""
        _log.warning("%s on %s %s", type(exc).__name__, request.method, request.url.path)
        problem = "a number that is too large, half of a character, or too many lists in lists"
        return render(ApiError(422, "invalid_request", f"The request has {problem}."))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        _log.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path)
        failure = ApiError(500, "internal_error", "Internal server error.")
        failure.headers.update(DEFAULT_HEADERS)  # this answer passes no middleware
        return render(failure)

    api_key = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)

    def caller(request: Request, _: str | None = Security(api_key)) -> Scope:
        """The tenant that :class:`RequestGate` found; the header is named for the schema."""
        tenant = getattr(request.state, "tenant", None)
        if not isinstance(tenant, Scope):
            raise ApiError(401, "unauthorized", f"Missing or invalid {API_KEY_HEADER} header.")
        return tenant

    def run_starter(scope: Scope = Depends(caller)) -> Scope:
        enforce(run_starts, scope.user_id, "run starts")
        return scope

    @app.get("/health", response_model=Health, tags=["system"])
    def health() -> Health:
        """Liveness: the process is up. Needs no key."""
        return Health(version=__version__)

    # Explicit descriptions keep the schema identical on every Python version (3.13
    # renamed the 422 reason phrase, which FastAPI would otherwise copy).
    errors: dict[int | str, dict[str, Any]] = {
        code: {"model": ErrorResponse, "description": description}
        for code, description in _ERROR_DESCRIPTIONS.items()
    }
    v1 = APIRouter(prefix=API_PREFIX, responses=errors)

    @v1.get("/agents", response_model=list[AgentView], tags=["agents"])
    def list_agents(scope: Scope = Depends(caller)) -> list[AgentView]:
        return [
            agent_view(spec, enabled=platform.agent_enabled(spec.id)) for spec in platform.agents()
        ]

    @v1.get("/agents/{agent_id}", response_model=AgentDetail, tags=["agents"])
    def get_agent(agent_id: str, scope: Scope = Depends(caller)) -> AgentDetail:
        spec = platform.agent(agent_id)
        return agent_detail(spec, enabled=platform.agent_enabled(spec.id))

    @v1.post(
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

    @v1.get("/campaigns/{campaign_id}", response_model=CampaignView, tags=["campaigns"])
    def get_campaign(campaign_id: str, scope: Scope = Depends(caller)) -> CampaignView:
        return campaign_view(platform.execution(scope, campaign_id))

    @v1.get("/workflows", response_model=list[WorkflowView], tags=["workflows"])
    def list_workflows(response: Response, scope: Scope = Depends(caller)) -> list[WorkflowView]:
        """The built-in workflows and your own.

        A workflow of yours can stop being valid, for example when a plugin is removed. It is
        then not listed. The header `X-Invalid-Workflows` has the ids of such workflows, and
        `GET /workflows/{id}` says what is wrong.
        """
        if invalid := platform.workflows.invalid(scope):
            response.headers["X-Invalid-Workflows"] = ", ".join(invalid)
        return [workflow_view(entry) for entry in platform.list_workflows(scope)]

    @v1.post(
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

    @v1.get("/workflows/{workflow_id}", response_model=WorkflowDetail, tags=["workflows"])
    def get_workflow(workflow_id: str, scope: Scope = Depends(caller)) -> WorkflowDetail:
        return workflow_detail(platform.workflow(scope, workflow_id))

    @v1.delete(
        "/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["workflows"]
    )
    def delete_workflow(workflow_id: str, scope: Scope = Depends(caller)) -> None:
        """Delete a workflow of yours. Its runs stay."""
        platform.workflows.delete(scope, workflow_id)

    @v1.post(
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

    @v1.get("/executions", response_model=list[ExecutionSummary], tags=["executions"])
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

    @v1.get("/executions/{execution_id}", response_model=ExecutionView, tags=["executions"])
    def get_execution(execution_id: str, scope: Scope = Depends(caller)) -> ExecutionView:
        return execution_view(platform.execution(scope, execution_id))

    @v1.post(
        "/executions/{execution_id}/resume",
        response_model=ExecutionView,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["executions"],
    )
    def resume_execution(execution_id: str, scope: Scope = Depends(run_starter)) -> ExecutionView:
        """Continue a paused, failed or interrupted run from its checkpoint."""
        platform.resume(scope, execution_id)
        return execution_view(platform.execution(scope, execution_id))

    @v1.post("/executions/{execution_id}/cancel", response_model=ExecutionView, tags=["executions"])
    def cancel_execution(execution_id: str, scope: Scope = Depends(caller)) -> ExecutionView:
        platform.cancel(scope, execution_id)
        return execution_view(platform.execution(scope, execution_id))

    @v1.post(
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

    @v1.get("/providers", response_model=list[ProviderView], tags=["system"])
    def list_providers(scope: Scope = Depends(caller)) -> list[ProviderView]:
        """Supported providers. Keys appear only as configured or not."""
        return [provider_view(info) for info in platform.providers()]

    @v1.get("/system/status", response_model=SystemStatus, tags=["system"])
    def system_status(scope: Scope = Depends(caller)) -> SystemStatus:
        return SystemStatus(
            version=__version__,
            auth="api_key",
            keys_configured=len(scopes),
            rate_limit_per_minute=settings.api_rate_limit,
            run_limit_per_minute=settings.api_run_limit,
            **asdict(platform.status()),
        )

    app.include_router(v1)
    app.include_router(create_router(platform, run_starts))
    add_docs(app)
    add_web_app(app, web_root)
    return app
