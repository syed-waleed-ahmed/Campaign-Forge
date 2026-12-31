"""The routes of ``/api/v2``. Each one maps a request to one call of the service layer."""

from __future__ import annotations

from functools import partial
from typing import Any

from fastapi import APIRouter, Depends, Request, Security
from fastapi.security import APIKeyCookie, APIKeyHeader

from ...domain.scope import Scope
from ...security.limits import SlidingWindowLimiter
from ...services import Platform
from ..browser import SESSION_COOKIE, V2_PREFIX
from ..errors import ApiError, enforce
from ..models import ErrorResponse
from . import (
    audiences,
    brand_check,
    brands,
    brief,
    browser_session,
    campaigns,
    content,
    facts,
    launch,
    learning,
    manage,
    progress,
    publishing,
    results,
    results_sources,
    sources,
    type_advice,
)
from .assistant import add_assistant_routes
from .connectors import add_connector_routes
from .members import add_member_routes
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
        403: "Your role may not do this, or the X-CF-Client header is missing",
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

    def run_starter(scope: Scope = Depends(caller)) -> Scope:
        enforce(run_starts, scope.user_id, "run starts")
        return scope

    detail = partial(campaigns.campaign_view, platform)
    browser_session.add_routes(router, platform, caller)
    add_member_routes(router, platform, caller)
    campaigns.add_routes(router, platform, caller, run_starter)
    content.add_routes(router, platform, caller)
    brief.add_routes(router, caller)
    type_advice.add_routes(router, platform, caller, run_starter)
    facts.add_routes(router, platform, caller)
    sources.add_routes(router, platform, caller)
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
    results_sources.add_routes(router, platform, caller)
    publishing.add_routes(router, platform, caller)
    add_run_routes(router, platform, caller, run_starter)
    add_strategy_routes(router, platform, caller)
    add_settings_routes(router, platform, caller)
    add_webhook_routes(router, platform, caller)
    add_connector_routes(router, platform, caller)
    return router
