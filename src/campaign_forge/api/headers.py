"""The security headers of every answer, errors included (docs/SECURITY.md, HTTP API).

The defaults fit an answer of the API: it is not a page, it is private, and no other site may
read it. A route that needs something else sets the header itself, and that one stays: the
pages of the web app, its files, and ``/docs``.

``Strict-Transport-Security`` is missing on purpose. It speaks for the whole host name and for
a long time, so it belongs to the proxy that has the certificate (docs/DEPLOYMENT.md).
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


class SecurityHeaders:
    """Adds the headers that an answer does not have yet. The outermost middleware."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in DEFAULT_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        await self._app(scope, receive, send_with_headers if scope["type"] == "http" else send)
