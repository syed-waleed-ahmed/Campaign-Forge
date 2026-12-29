"""How a browser gets access to ``/api/v2``: a session cookie instead of a key (ADR-042).

* **Signing in** is a ``POST /api/v2/session`` with the API key in its usual header, or with
  the one-time token of a sign-in link. :class:`~campaign_forge.api.gate.RequestGate` checks
  both, so there is no route that works without a check.
* **The cookie** is ``HttpOnly``, so scripts cannot read it, ``SameSite=Strict``, so other
  sites cannot use it, and ``Secure`` on HTTPS.
* **Writes** also need the header ``X-CF-Client``. A page from another port of the same
  computer counts as the same site, but it cannot send this header without permission that
  the server never gives.
"""

from __future__ import annotations

from collections.abc import Iterable
from http.cookies import CookieError, SimpleCookie

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

from ..domain.scope import Scope
from ..exceptions import StorageError
from ..services import LoginLinks, SessionService
from .errors import ApiError

V2_PREFIX = "/api/v2/"
SESSION_PATH = f"{V2_PREFIX}session"
SESSION_COOKIE = "cf_session"
CLIENT_HEADER = "X-CF-Client"
LOGIN_TOKEN_HEADER = "X-CF-Login-Token"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def signs_in(method: str, path: str) -> bool:
    return method == "POST" and path == SESSION_PATH


def session_token(headers: Headers) -> str | None:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(SESSION_COOKIE)
    except CookieError:
        return None
    return cookie.value if cookie else None


class BrowserAccess:
    """Finds the tenant of a session.

    A session is worth no more than what opened it: it ends when its API key is removed from
    the settings, and one of the local user works only on a server that has sign-in links.
    """

    def __init__(
        self, sessions: SessionService, *, tenants: Iterable[Scope], links: LoginLinks | None
    ) -> None:
        self._sessions = sessions
        self._tenants = {*tenants, *([Scope.local()] if links is not None else [])}
        self._links = links

    def redeem(self, token: str) -> Scope | None:
        """The tenant that a sign-in link opens, once."""
        return self._links.redeem(token) if self._links is not None else None

    async def session_tenant(self, method: str, headers: Headers) -> Scope:
        token = session_token(headers)
        session = None
        if token:
            try:
                # The database may be busy, and this runs before every other request.
                session = await run_in_threadpool(self._sessions.find, token)
            except StorageError as exc:
                raise ApiError(500, "storage_error", str(exc)) from exc
        if session is None or session.scope not in self._tenants:
            raise ApiError(401, "unauthorized", "Sign in first, or send an API key.")
        if method not in _SAFE_METHODS and not headers.get(CLIENT_HEADER):
            raise ApiError(
                403, "missing_header", f"A change from a browser needs the {CLIENT_HEADER} header."
            )
        return session.scope
