"""What each endpoint asks for: the one place where that is decided (ADR-073).

A new endpoint gets a line in :data:`ENDPOINTS`. Without one it is refused for everybody, and
``tests/test_permissions.py`` names it. :func:`check_permission` is a dependency of the whole
application, so no router can leave it out.
"""

from __future__ import annotations

from typing import Final

from fastapi import Request
from starlette.types import Scope as Connection

from ..domain.members import Access, Permission
from ..logging_config import get_logger
from .errors import ApiError

#: Everything below this path needs a permission.
PROTECTED = "/api/"

#: For somebody who is not signed in yet. Such a path has no parameters.
OPEN: Final = None
READ = Permission.READ
EDIT = Permission.EDIT
APPROVE = Permission.APPROVE
SEND = Permission.SEND
DELETE = Permission.DELETE
MEMBERS = Permission.MEMBERS

ENDPOINTS: dict[str, Permission | None] = {
    # Not signed in yet
    "GET /api/v2/sign-in": OPEN,
    "POST /api/v2/sign-in": OPEN,
    "POST /api/v2/sign-in/link": OPEN,
    "POST /api/v2/sign-in/link/password": OPEN,
    # Signed in
    "GET /api/v2/session": READ,
    "POST /api/v2/session": READ,
    "DELETE /api/v2/session": READ,
    "GET /api/v2/settings": READ,
    "GET /api/v2/sessions": READ,
    "DELETE /api/v2/sessions": READ,
    "PUT /api/v2/session/password": READ,
    # Members
    "GET /api/v2/members": MEMBERS,
    "POST /api/v2/members": MEMBERS,
    "PATCH /api/v2/members/{member_id}": MEMBERS,
    "DELETE /api/v2/members/{member_id}": MEMBERS,
    "POST /api/v2/members/{member_id}/link": MEMBERS,
    # Campaigns
    "GET /api/v2/campaign-types": READ,
    "POST /api/v2/campaign-types/suggestions": EDIT,
    "GET /api/v2/campaign-types/suggestions/{suggestion_id}": READ,
    "GET /api/v2/campaigns": READ,
    "POST /api/v2/campaigns": EDIT,
    "GET /api/v2/campaigns/{campaign_id}": READ,
    "PATCH /api/v2/campaigns/{campaign_id}": EDIT,
    "DELETE /api/v2/campaigns/{campaign_id}": DELETE,
    "GET /api/v2/campaigns/{campaign_id}/plan": READ,
    "POST /api/v2/campaigns/{campaign_id}/generate": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/resume": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/cancel": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/export": READ,
    "GET /api/v2/campaigns/{campaign_id}/content/{content_id}": READ,
    "GET /api/v2/campaigns/{campaign_id}/content/{content_id}/versions": READ,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/versions": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/check": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/versions/{number}/restore": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/content/{content_id}/compare": READ,
    "GET /api/v2/brief-options": READ,
    "GET /api/v2/campaigns/{campaign_id}/facts": READ,
    "POST /api/v2/campaigns/{campaign_id}/facts": EDIT,
    "PUT /api/v2/campaigns/{campaign_id}/facts/{fact_id}": EDIT,
    "DELETE /api/v2/campaigns/{campaign_id}/facts/{fact_id}": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/facts/{fact_id}/replace": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/facts/{fact_id}/replace-in-brief": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/sources": READ,
    "POST /api/v2/campaigns/{campaign_id}/sources": EDIT,
    "PUT /api/v2/campaigns/{campaign_id}/sources/{source_id}": EDIT,
    "DELETE /api/v2/campaigns/{campaign_id}/sources/{source_id}": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/accepted": EDIT,
    "DELETE /api/v2/campaigns/{campaign_id}/content/{content_id}/accepted/{accepted_id}": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/approval": APPROVE,
    "DELETE /api/v2/campaigns/{campaign_id}/content/{content_id}/approval": APPROVE,
    "GET /api/v2/campaigns/{campaign_id}/launch": READ,
    "POST /api/v2/campaigns/{campaign_id}/status": APPROVE,
    "GET /api/v2/campaigns/{campaign_id}/activity": READ,
    "GET /api/v2/campaigns/{campaign_id}/content/{content_id}/refine": READ,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/refine": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/options": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/options/{options_id}/pick": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/options/{options_id}/dismiss": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/assistant": READ,
    "DELETE /api/v2/campaigns/{campaign_id}/assistant": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/assistant/messages": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/assistant/retry": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/assistant/stop": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/assistant/proposals/{proposal_id}/apply": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/assistant/proposals/{proposal_id}/dismiss": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/run": READ,
    "GET /api/v2/attention": READ,
    "POST /api/v2/campaigns/{campaign_id}/duplicate": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/archive": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/unarchive": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/extent": READ,
    "GET /api/v2/campaigns/{campaign_id}/audience-draft": READ,
    "GET /api/v2/campaigns/{campaign_id}/brand-check": READ,
    "POST /api/v2/campaigns/{campaign_id}/brand-check": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/results": READ,
    "POST /api/v2/campaigns/{campaign_id}/results/preview": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/results/imports": EDIT,
    "DELETE /api/v2/campaigns/{campaign_id}/results/imports/{import_id}": EDIT,
    "PUT /api/v2/campaigns/{campaign_id}/results/targets/{metric}": EDIT,
    "DELETE /api/v2/campaigns/{campaign_id}/results/targets/{metric}": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/results/compare": READ,
    "GET /api/v2/results/sources": READ,
    "POST /api/v2/campaigns/{campaign_id}/results/sources/{source}/preview": EDIT,
    "POST /api/v2/campaigns/{campaign_id}/results/sources/{source}/imports": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/links": READ,
    "PUT /api/v2/campaigns/{campaign_id}/landing-page": EDIT,
    "GET /api/v2/campaigns/{campaign_id}/calendar": READ,
    "GET /api/v2/campaigns/{campaign_id}/exports/{file}": READ,
    "GET /api/v2/campaigns/{campaign_id}/strategy": READ,
    # Other programs: the webhook, Buffer and Brevo
    "GET /api/v2/webhook": READ,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/deliveries": SEND,
    "GET /api/v2/webhook/deliveries": READ,
    "POST /api/v2/webhook/deliveries/{delivery_id}/repeat": SEND,
    "GET /api/v2/connectors": READ,
    "GET /api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/buffer": READ,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/buffer": SEND,
    "GET /api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/brevo": READ,
    "POST /api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/brevo": SEND,
    "GET /api/v2/campaigns/{campaign_id}/deliveries": READ,
    "GET /api/v2/deliveries": READ,
    # Brands and audiences
    "GET /api/v2/learning": READ,
    "GET /api/v2/brands/{brand_id}/suggestions": READ,
    "POST /api/v2/brands/{brand_id}/suggestions": EDIT,
    "GET /api/v2/audiences": READ,
    "POST /api/v2/audiences": EDIT,
    "GET /api/v2/audiences/{audience_id}": READ,
    "PUT /api/v2/audiences/{audience_id}": EDIT,
    "DELETE /api/v2/audiences/{audience_id}": EDIT,
    "GET /api/v2/brands": READ,
    "POST /api/v2/brands": EDIT,
    "GET /api/v2/brands/{brand_id}": READ,
    "PUT /api/v2/brands/{brand_id}": EDIT,
    "DELETE /api/v2/brands/{brand_id}": EDIT,
    "POST /api/v2/brands/drafts": EDIT,
    "GET /api/v2/brands/drafts/{draft_id}": READ,
    # Runs
    "GET /api/v2/runs": READ,
    "GET /api/v2/runs/{run_id}": READ,
    "GET /api/v2/runs/{run_id}/steps/{step_id}": READ,
    "POST /api/v2/runs/{run_id}/steps/{step_id}/approve": APPROVE,
    "POST /api/v2/runs/{run_id}/steps/{step_id}/reject": APPROVE,
    "POST /api/v2/runs/{run_id}/resume": EDIT,
    "POST /api/v2/runs/{run_id}/pause": EDIT,
    "POST /api/v2/runs/{run_id}/cancel": EDIT,
    "DELETE /api/v2/runs/{run_id}": DELETE,
    # API v1: programs, with a key
    "GET /api/v1/agents": READ,
    "GET /api/v1/agents/{agent_id}": READ,
    "POST /api/v1/campaigns": EDIT,
    "GET /api/v1/campaigns/{campaign_id}": READ,
    "GET /api/v1/workflows": READ,
    "POST /api/v1/workflows": EDIT,
    "GET /api/v1/workflows/{workflow_id}": READ,
    "DELETE /api/v1/workflows/{workflow_id}": EDIT,
    "POST /api/v1/workflows/{workflow_id}/run": EDIT,
    "GET /api/v1/executions": READ,
    "GET /api/v1/executions/{execution_id}": READ,
    "POST /api/v1/executions/{execution_id}/resume": EDIT,
    "POST /api/v1/executions/{execution_id}/cancel": EDIT,
    "POST /api/v1/executions/{execution_id}/approve": APPROVE,
    "GET /api/v1/providers": READ,
    "GET /api/v1/system/status": READ,
}

_REFUSED = {
    READ: "You may not read this.",
    EDIT: "A viewer can read everything, but not change it.",
    APPROVE: "Only an approver or an owner can decide this.",
    SEND: "Only an approver or an owner can send a text.",
    DELETE: "Only an owner can delete a campaign or the record of a run for good. "
    "A campaign can be moved to the archive.",
    MEMBERS: "Only an owner who is signed in with a password can manage the members.",
}

_log = get_logger("api")


def asked_path(connection: Connection) -> str:
    """The path of a request, without the prefix that a proxy adds."""
    path: str = connection.get("path", "")
    return path.removeprefix(connection.get("root_path", ""))


def is_open(method: str, path: str) -> bool:
    """Whether the gate lets somebody through who is not signed in."""
    return ENDPOINTS.get(f"{method} {path}", READ) is OPEN


def access_of(request: Request) -> Access:
    """Who makes the request, as :class:`~campaign_forge.api.gate.RequestGate` found out."""
    access = getattr(request.state, "access", None)
    if not isinstance(access, Access):
        raise ApiError(401, "unauthorized", "Sign in first, or send an API key.")
    return access


def check_permission(request: Request) -> None:
    """Refuse a request that its sender may not make. It goes by the route that answers, and
    not by the address, so two routes for similar addresses cannot be mixed up."""
    if not asked_path(request.scope).startswith(PROTECTED):
        return
    endpoint = f"{request.method} {getattr(request.scope.get('route'), 'path', '')}"
    if endpoint not in ENDPOINTS:
        _log.error("%s has no line in api/permissions.py, so it is refused.", endpoint)
        raise ApiError(403, "forbidden", f"{endpoint} has no permission in api/permissions.py yet.")
    needed = ENDPOINTS[endpoint]
    if needed is OPEN:
        return
    if needed not in access_of(request).permissions:
        raise ApiError(403, "forbidden", _REFUSED[needed])
