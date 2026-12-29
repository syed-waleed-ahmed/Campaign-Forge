"""``python -m campaign_forge.api [--host HOST] [--port PORT]``: serve the API with uvicorn.

:func:`serve_local` is the server of ``campaign-forge serve``: the web app for the user of
this computer, who signs in with a link instead of a key.
"""

from __future__ import annotations

import argparse
import socket
from collections.abc import Callable

import uvicorn

from ..config import Settings
from ..domain.scope import Scope
from ..exceptions import ConfigurationError
from ..services import LoginLinks
from .app import create_app
from .gate import check_keys
from .request_log import configure_server_logs

LOCAL_HOST = "127.0.0.1"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m campaign_forge.api")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: localhost)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    try:
        check_keys(Settings().api_key_values)
    except ConfigurationError as exc:
        parser.error(str(exc))  # one line, not the traceback of a server that did not start
    uvicorn.run("campaign_forge.api.app:create_app", factory=True, host=args.host, port=args.port)


class _LocalServer(uvicorn.Server):
    """Calls ``announce`` with the port once the server accepts connections."""

    def __init__(self, config: uvicorn.Config, announce: Callable[[int], None]) -> None:
        super().__init__(config)
        self._announce = announce

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        self._announce(self.servers[0].sockets[0].getsockname()[1])


def serve_local(settings: Settings, *, port: int, announce: Callable[[str], None]) -> None:
    """Serve the web app and the API on this computer only, until it is stopped.

    ``announce`` gets the address that signs in one browser. The token is in the fragment of
    the address, which a browser does not send, so it is in no log.
    """
    links = LoginLinks()
    app = create_app(settings, links=links)
    token = links.issue(Scope.local())
    config = uvicorn.Config(app, host=LOCAL_HOST, port=port, log_level="warning")
    configure_server_logs(settings)
    _LocalServer(
        config, lambda bound: announce(f"http://{LOCAL_HOST}:{bound}/login#token={token}")
    ).run()


if __name__ == "__main__":  # pragma: no cover
    main()
