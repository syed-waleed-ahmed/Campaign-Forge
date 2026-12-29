"""``campaign-forge serve``: the web app and its API on this computer.

It listens on 127.0.0.1 only and prints a link that signs in one browser. The session lasts a
week, also over a restart, and works on the same campaigns, brands and runs as the command
line. To serve other people, run ``python -m campaign_forge.api`` with ``CF_API_KEYS``.
"""

from __future__ import annotations

import argparse
from typing import Any

from rich.console import Console

from .config import Settings
from .exceptions import ConfigurationError


def _port(value: str) -> int:
    """argparse type for ``--port`` (0: any free one)."""
    if not value.isdecimal() or int(value) > 65535:
        raise argparse.ArgumentTypeError(f"expected a port from 0 to 65535, got {value!r}")
    return int(value)


def add_serve_command(subparsers: Any) -> None:
    serve = subparsers.add_parser("serve", help="Open the web app on this computer")
    serve.add_argument("--port", type=_port, default=8000, help="Default: 8000 (0: any free one)")
    serve.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    serve.set_defaults(func=cmd_serve, needs_settings=True)


def cmd_serve(args: argparse.Namespace, console: Console, settings: Settings) -> int:
    try:
        from .api.__main__ import serve_local
        from .api.web import web_app_is_built
    except ImportError as exc:
        raise ConfigurationError(
            'The web app needs the "api" extra: pip install "campaign-forge[api]"'
        ) from exc
    if not web_app_is_built():
        raise ConfigurationError(
            "The web app is not built yet. In the folder web/ run: npm ci && npm run build"
        )

    def announce(link: str) -> None:
        console.print("[bold]Campaign Forge is running.[/bold] Open this link to sign in:\n")
        console.print(link, soft_wrap=True, markup=False, highlight=False)
        console.print("\nThe link works once; the browser then stays signed in for a week.")
        console.print("Press Ctrl+C to stop.")

    serve_local(settings, port=args.port, announce=announce)
    return 0
