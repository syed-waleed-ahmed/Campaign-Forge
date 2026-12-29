"""An id for every request, in the answer and in the log lines that belong to it (ADR-063).

:class:`RequestIds` is the outermost middleware of the app. The id goes into the
``X-Request-ID`` header of the answer, into the body of an error, and into every log line
that is written while the request is handled, also by the run that it starts.

The server makes the id. It does not take one from the client: what a stranger sends does
not belong in a log.
"""

from __future__ import annotations

import logging
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Send
from starlette.types import Scope as Connection

from ..config import Settings
from ..logging_config import (
    add_log_context,
    configure_logging,
    current_log_context,
    get_logger,
    include_server_logs,
)

REQUEST_ID_HEADER = "X-Request-ID"
#: Requests below this path are logged. The page, its files and ``/health`` are not.
_LOGGED = "/api/"

_log = get_logger("api")


def request_id() -> str | None:
    """The id of the request that is handled now."""
    return current_log_context().get("request_id")


def configure_server_logs(settings: Settings) -> None:
    """Logs of the API and of uvicorn, in the format of the settings and redacted.

    Call it after uvicorn has set up its own logs. As JSON, :class:`RequestIds` writes the
    line of each request, so uvicorn's own is turned off.
    """
    configure_logging(
        settings.log_level, secrets=settings.secret_values(), log_format=settings.log_format
    )
    include_server_logs("uvicorn.error", settings.log_format)
    if settings.log_format == "json":
        access = logging.getLogger("uvicorn.access")
        access.handlers, access.propagate = [], False  # uvicorn asks whether it has a handler


class RequestIds:
    """Gives each request an id and, if ``log_requests``, writes one log line for it."""

    def __init__(self, app: ASGIApp, *, log_requests: bool) -> None:
        self._app = app
        self._log_requests = log_requests

    async def __call__(self, connection: Connection, receive: Receive, send: Send) -> None:
        if connection["type"] != "http":
            await self._app(connection, receive, send)
            return
        # The server handles each request in a task of its own, so this ends with it. The
        # handler of an unexpected error runs after this middleware and still needs it.
        add_log_context(request_id=uuid.uuid4().hex)
        started = time.perf_counter()
        status = 500  # what an error answers that nothing below handled

        async def tagged(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id() or ""
            await send(message)

        try:
            await self._app(connection, receive, tagged)
        finally:
            if self._log_requests and connection["path"].startswith(_LOGGED):
                self._write(connection, status, time.perf_counter() - started)

    @staticmethod
    def _write(connection: Connection, status: int, seconds: float) -> None:
        # Names of the OpenTelemetry HTTP conventions, where one fits. No query: only the
        # path says which part of the API was used.
        fields = {
            "http.request.method": connection["method"],
            "url.path": connection["path"],
            "http.response.status_code": status,
            "duration_s": round(seconds, 4),
        }
        _log.info(
            "%s %s %d", connection["method"], connection["path"], status, extra={"fields": fields}
        )
