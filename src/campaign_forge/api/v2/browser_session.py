"""Signing in with a browser, and out of it again."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, Request, Response, status

from ... import __version__
from ...domain.scope import Scope
from ...services import Platform
from ...services.sessions import SESSION_LIFETIME
from ..browser import SESSION_COOKIE, V2_PREFIX, came_over_https, session_token
from .models import SessionInfo

_PATH = V2_PREFIX.rstrip("/")


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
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
            path=_PATH,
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
        response.delete_cookie(SESSION_COOKIE, path=_PATH, httponly=True, samesite="strict")
