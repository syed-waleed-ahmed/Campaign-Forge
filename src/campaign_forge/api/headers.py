"""The security headers of every answer, errors included (docs/SECURITY.md, HTTP API).

The defaults fit an answer of the API: it is not a page, it is private, and no other site may
read it. A route that needs something else sets the header itself, and that one stays: the
pages of the web app, its files, and ``/docs``.

``Strict-Transport-Security`` is not among them. It speaks for the whole host name and for a
long time, so it belongs to the proxy that has the certificate (docs/DEPLOYMENT.md). For a
proxy that cannot send it, ``CF_API_HSTS_SECONDS`` makes the server send it, and only on answers
to requests that came over HTTPS.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

DEFAULT_HEADERS: Mapping[str, str] = MappingProxyType(
    {
        # Whatever a browser makes of an answer, it runs and loads nothing.
        "Content-Security-Policy": (
            "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Cache-Control": "no-store",
    }
)
HSTS = "Strict-Transport-Security"


def https_only(scheme: object, seconds: int) -> str | None:
    """What ``Strict-Transport-Security`` says on an answer, or None if the answer has none.

    Whether a request came over HTTPS, the server knows from a proxy that it believes
    (``FORWARDED_ALLOW_IPS``): a browser ignores the header over HTTP, so it would say
    nothing there.
    """
    return f"max-age={seconds}" if seconds > 0 and scheme == "https" else None


class SecurityHeaders:
    """Adds the headers that an answer does not have yet.

    With ``hsts_seconds``, an answer to a request over HTTPS also tells the browser to use
    nothing else for this host name for that long.
    """

    def __init__(self, app: ASGIApp, *, hsts_seconds: int = 0) -> None:
        self._app = app
        self._hsts_seconds = hsts_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        hsts = https_only(scope.get("scheme"), self._hsts_seconds)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in DEFAULT_HEADERS.items():
                    headers.setdefault(name, value)
                if hsts is not None:
                    headers.setdefault(HSTS, hsts)
            await send(message)

        await self._app(scope, receive, send_with_headers if scope["type"] == "http" else send)
