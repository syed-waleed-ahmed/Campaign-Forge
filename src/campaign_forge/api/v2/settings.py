"""``/api/v2/settings`` and ``/sessions``: how this installation is set, and who is signed in.

Nothing here changes a setting: the values come from the environment and ``.env``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from ... import __version__
from ...domain.scope import Scope
from ...services import Platform
from ...services.installation import Installation, ProviderUse
from ..browser import SESSION_COOKIE, V2_PREFIX, session_token
from ..gate import REQUESTS_OF_A_PAGE
from ..permissions import access_of


class ProviderUseInfo(BaseModel):
    name: str
    display_name: str
    ready: bool = Field(description="Its key is set, or it needs none.")
    has_model: bool = Field(
        description="False: name one in CF_PROVIDER_MODELS. Without it no request goes there."
    )
    refused: bool = Field(description="Not free, so CF_FREE_ONLY refuses it.")
    data_use_notice: str


class ModelUseInfo(BaseModel):
    provider: str
    model: str
    agents: list[str] = Field(
        description="An agent that judges texts can have two models: it avoids that of the writer."
    )


class KeyInfo(BaseModel):
    setting: str = Field(description="The name of the environment variable.")
    used_for: str
    is_set: bool = Field(description="No part of the key is ever in an answer.")


class RunBudgetInfo(BaseModel):
    workflow: str
    max_llm_calls: int
    max_total_tokens: int
    max_wall_seconds: float


class CallLimits(BaseModel):
    max_tokens: int = Field(description="Of one answer, for agents without a value of their own.")
    max_retries: int
    request_timeout_s: float


class ServerLimits(BaseModel):
    requests_per_minute: int = Field(description="With one API key.")
    browser_requests_per_minute: int = Field(description="Of one user of the web app.")
    run_starts_per_minute: int
    max_active_runs: int


class LocationInfo(BaseModel):
    database: str
    runs: str
    env_file: str


class SettingsInfo(BaseModel):
    version: str
    simulated: bool
    free_only: bool
    provider: ProviderUseInfo
    fallbacks: list[ProviderUseInfo] = Field(description="In the order they are tried.")
    models: list[ModelUseInfo]
    problems: list[str] = Field(description="Why some agents have no model.")
    keys: list[KeyInfo]
    research_tools: list[str]
    call_limits: CallLimits
    server_limits: ServerLimits
    budgets: list[RunBudgetInfo] = Field(description="Where a run of each workflow stops.")
    location: LocationInfo | None = Field(
        description="Paths on the server. Only for the user of this computer."
    )


class OpenSession(BaseModel):
    started_at: datetime
    expires_at: datetime
    current: bool = Field(description="The session of this request.")


def _provider(use: ProviderUse) -> ProviderUseInfo:
    return ProviderUseInfo.model_validate(use, from_attributes=True)


def _settings(platform: Platform, found: Installation, *, local: bool) -> SettingsInfo:
    settings, state = platform.settings, platform.status()
    location = None
    if local:  # others need not know the folders of this server
        location = LocationInfo(
            database=str(found.location.database),
            runs=str(found.location.runs),
            env_file=str(found.location.env_file),
        )
    return SettingsInfo(
        version=__version__,
        simulated=state.simulated,
        free_only=settings.free_only,
        provider=_provider(found.provider),
        fallbacks=[_provider(use) for use in found.fallbacks],
        models=[ModelUseInfo.model_validate(use, from_attributes=True) for use in found.models],
        problems=list(found.problems),
        keys=[KeyInfo.model_validate(key, from_attributes=True) for key in found.keys],
        research_tools=state.research_tools,
        call_limits=CallLimits(
            max_tokens=settings.max_tokens,
            max_retries=settings.max_retries,
            request_timeout_s=settings.request_timeout,
        ),
        server_limits=ServerLimits(
            requests_per_minute=settings.api_rate_limit,
            browser_requests_per_minute=settings.api_rate_limit * REQUESTS_OF_A_PAGE,
            run_starts_per_minute=settings.api_run_limit,
            max_active_runs=settings.api_max_active_runs,
        ),
        budgets=[
            RunBudgetInfo(
                workflow=budget.workflow,
                max_llm_calls=budget.limits.max_llm_calls,
                max_total_tokens=budget.limits.max_total_tokens,
                max_wall_seconds=budget.limits.max_wall_seconds,
            )
            for budget in found.budgets
        ],
        location=location,
    )


def add_settings_routes(
    router: APIRouter, platform: Platform, caller: Callable[..., Scope]
) -> None:
    @router.get("/settings", response_model=SettingsInfo, tags=["settings"])
    def get_settings(request: Request, scope: Scope = Depends(caller)) -> SettingsInfo:
        """How this server is set. To change a value, edit `.env` and start it again."""
        local = access_of(request).user == "local"
        return _settings(platform, platform.installation, local=local)

    @router.get("/sessions", response_model=list[OpenSession], tags=["session"])
    def list_sessions(request: Request, scope: Scope = Depends(caller)) -> list[OpenSession]:
        """The browsers that are signed in as you: with your password, with your key, or on this
        computer. Newest first."""
        member = access_of(request).member
        found = platform.sessions.open_sessions(
            scope, session_token(request.headers), member=member
        )
        return [OpenSession.model_validate(session, from_attributes=True) for session in found]

    @router.delete("/sessions", status_code=status.HTTP_204_NO_CONTENT, tags=["session"])
    def sign_out_everywhere(
        request: Request, response: Response, scope: Scope = Depends(caller)
    ) -> None:
        """End every session of yours, also the one of this request."""
        platform.sessions.close_all(scope, member=access_of(request).member)
        response.delete_cookie(
            SESSION_COOKIE, path=V2_PREFIX.rstrip("/"), httponly=True, samesite="strict"
        )
