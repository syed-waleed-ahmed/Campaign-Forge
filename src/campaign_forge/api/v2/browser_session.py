"""Signing in with a browser, and out of it again."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response, status

from ... import __version__
from ...domain.members import Access
from ...domain.scope import Scope
from ...services import Platform
from ...services.sessions import SESSION_LIFETIME
from ..browser import SESSION_COOKIE, V2_PREFIX, came_over_https, session_token
from ..errors import ApiError
from ..permissions import access_of
from .models import SessionInfo

_PATH = V2_PREFIX.rstrip("/")


def session_info(platform: Platform, access: Access, expires_at: datetime | None) -> SessionInfo:
    state = platform.status()
    return SessionInfo(
        user=access.user,
        name=access.member.name if access.member else None,
        role=access.member.role if access.member else None,
        permissions=sorted(access.permissions),
        has_members=access.member is not None or bool(platform.members.all(access.scope)),
        expires_at=expires_at,
        provider=state.provider,
        simulated=state.simulated,
        version=__version__,
    )


def set_session(platform: Platform, request: Request, response: Response, token: str) -> None:
    """Give the browser a new session. The one it had ends, whoever it belonged to: nobody can
    then go on with a session that somebody else has put there or left there."""
    if before := session_token(request.headers):
        platform.sessions.close(before)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path=_PATH,
        secure=came_over_https(request),
        httponly=True,
        samesite="strict",
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    @router.post("/session", response_model=SessionInfo, tags=["session"])
    def sign_in(
        request: Request, response: Response, scope: Scope = Depends(caller)
    ) -> SessionInfo:
        """Open a browser session for the API key in `X-API-Key`.

        The answer sets an HttpOnly cookie that works for `/api/v2` only. Requests that
        change something also need the header `X-CF-Client` when they use the cookie.
        A member of a workspace signs in at `POST /sign-in` instead.
        """
        access = access_of(request)
        if access.member:  # the new session would have no role
            raise ApiError(409, "conflict", "You are signed in already.")
        token, session = platform.sessions.open(scope)
        set_session(platform, request, response, token)
        return session_info(platform, access, session.expires_at)

    @router.get("/session", response_model=SessionInfo, tags=["session"])
    def get_session(request: Request, scope: Scope = Depends(caller)) -> SessionInfo:
        """Who you are here, and what you may do."""
        token = session_token(request.headers)
        session = platform.sessions.find(token) if token else None
        own = session if session and session.scope == scope else None
        return session_info(platform, access_of(request), own.expires_at if own else None)

    @router.delete("/session", status_code=status.HTTP_204_NO_CONTENT, tags=["session"])
    def sign_out(request: Request, response: Response, scope: Scope = Depends(caller)) -> None:
        """End the session of the cookie. Other browsers stay signed in."""
        if token := session_token(request.headers):
            platform.sessions.close(token)
        response.delete_cookie(SESSION_COOKIE, path=_PATH, httponly=True, samesite="strict")
