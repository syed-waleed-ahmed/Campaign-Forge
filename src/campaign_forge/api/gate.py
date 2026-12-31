"""What the API decides about a request before it reads the body.

FastAPI reads and parses a body before it runs any dependency, so a check of the key
in a dependency comes too late: a stranger could make the server hold tens of
megabytes, and learned from a 422 how the API parses. :class:`RequestGate` is plain
ASGI middleware in front of the routes. In this order it:

1. refuses a client that sent too many wrong keys (429);
2. checks the key (401) and counts the request for it (429);
3. refuses a body over the limit (413), also one that does not say its length.

The routes still ask for the tenant the gate found, so a route that the gate does not
cover answers 401 instead of being open.

Below ``/api/v2/`` a browser can use its session instead of a key
(:class:`~campaign_forge.api.browser.BrowserAccess`). A key that is sent there is checked
and limited like everywhere else, also to sign in. The few endpoints that sign a member in are
open (:mod:`~campaign_forge.api.permissions`): they have no tenant, and a limit for each client.
"""

from __future__ import annotations

import hmac
import ipaddress
from collections.abc import Callable, Iterable, Mapping

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Send
from starlette.types import Scope as Connection

from ..domain.members import Access
from ..domain.scope import Scope
from ..exceptions import ConfigurationError
from ..logging_config import get_logger
from ..security.limits import SlidingWindowLimiter
from .browser import LOGIN_TOKEN_HEADER, V2_PREFIX, BrowserAccess, check_client, signs_in
from .errors import ApiError, enforce, rate_limited
from .permissions import PROTECTED, asked_path, is_open

API_KEY_HEADER = "X-API-Key"
#: Wrong keys one client address may send per minute. An address: see :func:`counted_as`.
WRONG_KEYS_PER_MINUTE = 10
#: How often one client address may use a password or the link of a member per minute. There is
#: another limit for each account (:mod:`~campaign_forge.services.members`).
SIGN_INS_PER_MINUTE = 20
#: The last bits of an IPv6 address name the interface, and the client chooses them itself
#: (RFC 4291): a connection has at least one /64 network.
_HOST_BITS = 64
#: The web app sends about this many requests for one page. So a person can open as many pages
#: in a minute as a program can send requests with a key.
REQUESTS_OF_A_PAGE = 5
#: Shorter keys are refused. The log redactor cannot hide them either: a replacement of
#: such a short text would hit ordinary words.
MIN_KEY_CHARS = 8
#: Shorter keys are accepted with a warning in the log.
STRONG_KEY_CHARS = 16

_log = get_logger("api")


def scope_for(key: str) -> Scope:
    """A stable, non-reversible tenant id for an API key."""
    return Scope.of_key(key)


def check_keys(keys: Iterable[str]) -> None:
    """Refuse keys that are easy to guess, and warn about short ones.

    Raises:
        ConfigurationError: if a key is too short. The message gives its position only.
    """
    create = 'Create one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
    for position, key in enumerate(keys, 1):
        if len(key) < MIN_KEY_CHARS:
            raise ConfigurationError(
                f"Key {position} in CF_API_KEYS has fewer than {MIN_KEY_CHARS} characters, so it "
                f"can be guessed. {create}"
            )
        if len(key) < STRONG_KEY_CHARS:
            _log.warning(
                "Key %d in CF_API_KEYS has fewer than %d characters. %s",
                position,
                STRONG_KEY_CHARS,
                create,
            )


class RequestGate:
    """Checks the client, the key and the size of a request before anything reads its body."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        tenants: Mapping[str, Scope],
        requests: SlidingWindowLimiter,
        max_body_bytes: int,
        render: Callable[[ApiError], JSONResponse],
        wrong_keys: SlidingWindowLimiter | None = None,
        browser: BrowserAccess | None = None,
    ) -> None:
        self._app = app
        self._keys = [(key.encode("utf-8"), Access.of_key(s)) for key, s in tenants.items()]
        self._requests = requests
        self._browser_requests = SlidingWindowLimiter(requests.limit * REQUESTS_OF_A_PAGE)
        self._max_body = max_body_bytes
        self._render = render
        self._wrong_keys = wrong_keys or SlidingWindowLimiter(WRONG_KEYS_PER_MINUTE)
        self._sign_ins = SlidingWindowLimiter(SIGN_INS_PER_MINUTE)
        self._browser = browser

    async def __call__(self, connection: Connection, receive: Receive, send: Send) -> None:
        path = asked_path(connection)
        if connection["type"] != "http" or not path.startswith(PROTECTED):
            await self._app(connection, receive, send)
            return
        state = connection.setdefault("state", {})
        try:
            if is_open(connection["method"], path):
                self._let_in(connection)
            else:
                access = await self._access(connection, path)
                by_browser = self._by_browser(connection, path)
                limiter = self._browser_requests if by_browser else self._requests
                enforce(limiter, access.limited_as, "requests")
                state["access"], state["tenant"] = access, access.scope
            receive = await self._limited(connection, receive)
        except ApiError as exc:
            await self._render(exc)(connection, receive, send)
            return
        await self._app(connection, receive, send)

    def _let_in(self, connection: Connection) -> None:
        """Count a request of somebody who is not signed in, before its body is read."""
        if connection["method"] == "GET":
            enforce(self._browser_requests, _address(connection), "requests")
            return
        check_client(Headers(scope=connection))
        enforce(self._sign_ins, _address(connection), "sign-ins from one address")

    def _by_browser(self, connection: Connection, path: str) -> bool:
        """Whether a request comes from the web app: it has a session instead of a key."""
        has_key = API_KEY_HEADER in Headers(scope=connection)
        return self._browser is not None and path.startswith(V2_PREFIX) and not has_key

    async def _access(self, connection: Connection, path: str) -> Access:
        if self._browser is None or not self._by_browser(connection, path):
            return self._key_access(connection)
        headers = Headers(scope=connection)
        if signs_in(connection["method"], path) and LOGIN_TOKEN_HEADER in headers:
            client = self._client(connection)
            access = self._browser.redeem(headers[LOGIN_TOKEN_HEADER])
            if access is None:
                self._count_wrong(client)
                raise ApiError(401, "unauthorized", "This sign-in link was used or has expired.")
            return access
        return await self._browser.session_access(connection["method"], headers)

    def _client(self, connection: Connection) -> str:
        """The address of the client, unless it has sent too many wrong keys."""
        client = _address(connection)
        retry = self._wrong_keys.blocked_for(client)
        if retry is not None:
            raise rate_limited(self._wrong_keys, retry, "wrong API keys")
        return client

    def _count_wrong(self, client: str) -> None:
        self._wrong_keys.check(client)
        if self._wrong_keys.blocked_for(client) is not None:
            _log.warning("%s sent %d wrong API keys.", client, self._wrong_keys.limit)

    def _key_access(self, connection: Connection) -> Access:
        """The access that the request's key gives.

        A client that is over the limit is refused with the right key too. Otherwise it
        could go on guessing and would see the difference.
        """
        if not self._keys:
            raise ApiError(
                401, "unauthorized", "API keys are not configured on this server (CF_API_KEYS)."
            )
        client = self._client(connection)
        given = next(
            (v for k, v in connection["headers"] if k.lower() == API_KEY_HEADER.lower().encode()),
            None,
        )
        matched: Access | None = None
        for known, access in self._keys:  # compare against every key: constant time
            if given is not None and hmac.compare_digest(given, known):
                matched = access
        if matched is not None:
            return matched
        if given:
            self._count_wrong(client)
        raise ApiError(
            401,
            "unauthorized",
            f"Missing or invalid {API_KEY_HEADER} header.",
            headers={"WWW-Authenticate": API_KEY_HEADER},
        )

    async def _limited(self, connection: Connection, receive: Receive) -> Receive:
        """``receive`` for the routes, once the body is known to be within the limit."""
        headers = Headers(scope=connection)
        declared = headers.get("content-length", "")
        # The server passes on no more than was declared, unless the body also comes in chunks:
        # then the length means nothing (RFC 9112, 6.3).
        if declared.isdecimal() and "transfer-encoding" not in headers:
            if int(declared) > self._max_body:
                raise self._too_large()
            return receive
        # The length is unknown until the end, so read up to the limit and hand it on.
        messages: list[Message] = []
        size, more = 0, True
        while more:
            message = await receive()
            messages.append(message)
            size += len(message.get("body", b""))
            more = message["type"] == "http.request" and message.get("more_body", False)
            if size > self._max_body:
                raise self._too_large()
        messages.reverse()

        async def replay() -> Message:
            return messages.pop() if messages else await receive()

        return replay

    def _too_large(self) -> ApiError:
        return ApiError(
            413,
            "too_large",
            f"The request body is over the limit of {self._max_body:,} bytes "
            "(CF_API_MAX_BODY_BYTES).",
        )


def _address(connection: Connection) -> str:
    """Where a request comes from, as the limits count it. Behind a proxy it is the address
    that the proxy names, if the server believes it (``FORWARDED_ALLOW_IPS``); uvicorn has put
    it here then."""
    return counted_as(str((connection.get("client") or ("unknown",))[0]))


def counted_as(address: str) -> str:
    """The name under which the limits count a client address.

    An IPv6 address counts as its /64 network. One connection has all the addresses of such a
    network, so a limit for each address would stop nobody who changes it with every request.
    An IPv4 address that is written as IPv6 (``::ffff:203.0.113.5``) counts as that IPv4 address.
    """
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv4Address):
        return str(ip)
    if ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ipaddress.IPv6Network((int(ip) >> _HOST_BITS << _HOST_BITS, 128 - _HOST_BITS)))
