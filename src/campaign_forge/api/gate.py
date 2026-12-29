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
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Iterable, Mapping

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Send
from starlette.types import Scope as Connection

from ..domain.scope import Scope
from ..exceptions import ConfigurationError
from ..logging_config import get_logger
from ..security.limits import SlidingWindowLimiter
from .errors import ApiError, enforce, rate_limited

API_KEY_HEADER = "X-API-Key"
#: Everything below this path needs a key.
PROTECTED = "/api/"
#: Wrong keys one client address may send per minute.
WRONG_KEYS_PER_MINUTE = 10
#: Shorter keys are refused. The log redactor cannot hide them either: a replacement of
#: such a short text would hit ordinary words.
MIN_KEY_CHARS = 8
#: Shorter keys are accepted with a warning in the log.
STRONG_KEY_CHARS = 16

_log = get_logger("api")


def scope_for(key: str) -> Scope:
    """A stable, non-reversible tenant id for an API key."""
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return Scope(org_id="api", user_id=f"key-{digest}")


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
    ) -> None:
        self._app = app
        self._tenants = [(key.encode("utf-8"), scope) for key, scope in tenants.items()]
        self._requests = requests
        self._max_body = max_body_bytes
        self._render = render
        self._wrong_keys = wrong_keys or SlidingWindowLimiter(WRONG_KEYS_PER_MINUTE)

    async def __call__(self, connection: Connection, receive: Receive, send: Send) -> None:
        path = connection.get("path", "").removeprefix(connection.get("root_path", ""))
        if connection["type"] != "http" or not path.startswith(PROTECTED):
            await self._app(connection, receive, send)
            return
        try:
            tenant = self._tenant(connection)
            enforce(self._requests, tenant.user_id, "requests")
            receive = await self._limited(connection, receive)
        except ApiError as exc:
            await self._render(exc)(connection, receive, send)
            return
        connection.setdefault("state", {})["tenant"] = tenant
        await self._app(connection, receive, send)

    def _tenant(self, connection: Connection) -> Scope:
        """The tenant of the request's key.

        A client that is over the limit is refused with the right key too. Otherwise it
        could go on guessing and would see the difference.
        """
        if not self._tenants:
            raise ApiError(
                401, "unauthorized", "API keys are not configured on this server (CF_API_KEYS)."
            )
        client = (connection.get("client") or ("unknown",))[0]
        retry = self._wrong_keys.blocked_for(client)
        if retry is not None:
            raise rate_limited(self._wrong_keys, retry, "wrong API keys")
        given = next(
            (v for k, v in connection["headers"] if k.lower() == API_KEY_HEADER.lower().encode()),
            None,
        )
        matched: Scope | None = None
        for known, scope in self._tenants:  # compare against every key: constant time
            if given is not None and hmac.compare_digest(given, known):
                matched = scope
        if matched is not None:
            return matched
        if given:
            self._wrong_keys.check(client)
            if self._wrong_keys.blocked_for(client) is not None:
                _log.warning("%s sent %d wrong API keys.", client, self._wrong_keys.limit)
        raise ApiError(
            401,
            "unauthorized",
            f"Missing or invalid {API_KEY_HEADER} header.",
            headers={"WWW-Authenticate": API_KEY_HEADER},
        )

    async def _limited(self, connection: Connection, receive: Receive) -> Receive:
        """``receive`` for the routes, once the body is known to be within the limit."""
        declared = Headers(scope=connection).get("content-length", "")
        if declared.isdecimal():  # the server never passes on more than was declared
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
