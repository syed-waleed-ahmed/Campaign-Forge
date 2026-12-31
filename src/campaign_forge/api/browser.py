"""How a browser gets access to ``/api/v2``: a session cookie instead of a key (ADR-043).

* **Signing in** is a ``POST /api/v2/session`` with the API key in its usual header, or with
  the one-time token of a sign-in link. :class:`~campaign_forge.api.gate.RequestGate` checks
  both, so there is no route that works without a check.
* **The cookie** is ``HttpOnly``, so scripts cannot read it, ``SameSite=Strict``, so other
  sites cannot use it, and ``Secure`` on HTTPS.
* **Writes** also need the header ``X-CF-Client``. A page from another port of the same
  computer counts as the same site, but it cannot send this header without permission that
  the server never gives.
* **A member** signs in with a password instead (ADR-073). The session is the same.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from http.cookies import CookieError, SimpleCookie

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import Request

from ..domain.members import Access
from ..domain.scope import Scope
from ..exceptions import StorageError
from ..logging_config import get_logger
from ..services import LoginLinks, SessionService
from .errors import ApiError

V2_PREFIX = "/api/v2/"
SESSION_PATH = f"{V2_PREFIX}session"
SESSION_COOKIE = "cf_session"
CLIENT_HEADER = "X-CF-Client"
LOGIN_TOKEN_HEADER = "X-CF-Login-Token"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_log = get_logger("api")


def signs_in(method: str, path: str) -> bool:
    return method == "POST" and path == SESSION_PATH


def came_over_https(request: Request) -> bool:
    """Whether the browser uses HTTPS, so that the cookie may never travel without it.

    A proxy says so in a header. The server believes it only from an address in
    ``FORWARDED_ALLOW_IPS``. Here any address is believed: whoever makes the header up only
    gets a cookie that is no use over HTTP. But the limit on wrong keys cannot tell clients
    apart then, so the log says it.
    """
    if request.url.scheme == "https":
        return True
    said = request.headers.get("x-forwarded-proto", "").split(",")[0]
    if said.strip().lower() != "https":
        return False
    _warn_of_proxy(request.client.host if request.client else "unknown")
    return True


@lru_cache(maxsize=1)
def _warn_of_proxy(address: str) -> None:
    _log.warning(
        "A proxy at %s is not in FORWARDED_ALLOW_IPS, so all of its clients share one limit on "
        "wrong API keys (docs/DEPLOYMENT.md).",
        address,
    )


def session_token(headers: Headers) -> str | None:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(SESSION_COOKIE)
    except CookieError:
        return None
    return cookie.value if cookie else None


def check_client(headers: Headers) -> None:
    """
    Raises:
        ApiError: if a change could come from another site.
    """
    if not headers.get(CLIENT_HEADER):
        raise ApiError(
            403, "missing_header", f"A change from a browser needs the {CLIENT_HEADER} header."
        )


class BrowserAccess:
    """Finds out who a session belongs to.

    A session is worth no more than what opened it: it ends when its API key is removed from
    the settings, one of the local user works only on a server that has sign-in links, and one
    of a member ends with the member.
    """

    def __init__(
        self, sessions: SessionService, *, tenants: Iterable[Scope], links: LoginLinks | None
    ) -> None:
        self._sessions = sessions
        self._tenants = {*tenants, *([Scope.local()] if links is not None else [])}
        self._links = links

    def redeem(self, token: str) -> Access | None:
        """What a sign-in link opens, once."""
        scope = self._links.redeem(token) if self._links is not None else None
        return None if scope is None else _without_member(scope)

    async def session_access(self, method: str, headers: Headers) -> Access:
        token = session_token(headers)
        session = None
        if token:
            try:
                # The database may be busy, and this runs before every other request.
                session = await run_in_threadpool(self._sessions.find, token)
            except StorageError as exc:
                raise ApiError(500, "storage_error", str(exc)) from exc
        if session is None or not (session.member or session.scope in self._tenants):
            raise ApiError(401, "unauthorized", "Sign in first, or send an API key.")
        if method not in _SAFE_METHODS:
            check_client(headers)
        if session.member:
            return Access.of_member(session.member)
        return _without_member(session.scope)


def _without_member(scope: Scope) -> Access:
    return Access.of_local() if scope == Scope.local() else Access.of_key(scope)
