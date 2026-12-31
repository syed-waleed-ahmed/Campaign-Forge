"""The HTTP API (``[api]`` extra): a thin mapping over :class:`~campaign_forge.services.Platform`.

Run it with ``uvicorn campaign_forge.api.app:create_app --factory`` or
``python -m campaign_forge.api``. See docs/API.md and the OpenAPI schema in
docs/openapi.json.

* **Authentication.** Every ``/api/v1`` endpoint needs an ``X-API-Key`` header
  matching one of ``CF_API_KEYS``. With no keys configured, they answer 401: the
  API is closed by default. ``/health`` is open.
  The key is checked before the body is read, and a client that sends ten wrong keys in
  a minute has to wait (:mod:`~campaign_forge.api.gate`).
* **Tenancy.** Each key is its own scope, so clients never see each other's runs
  or workflows. The members of a workspace share one (ADR-073).
* **Permissions.** What a request may do is decided in one table for all endpoints
  (:mod:`~campaign_forge.api.permissions`).
* **Limits.** The size of a body, requests per minute and run starts per minute per key,
  plus a cap on background runs executing at once. A limited request gets 429 (503 when the
  server is at capacity) with ``Retry-After``.
* **Errors.** One JSON shape: ``{"error": {"type", "message", "details", "request_id"}}``.
  Messages are redacted, and unexpected errors return a generic 500.
* **Request ids.** Every answer has an ``X-Request-ID`` header, and the log lines of the
  request have the same id (:mod:`~campaign_forge.api.request_log`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI

from .. import __version__
from ..config import Settings
from ..logging_config import get_logger
from ..security.limits import SlidingWindowLimiter
from ..services import LoginLinks, Platform
from .browser import BrowserAccess
from .docs import add_docs
from .failures import add_error_handlers, renderer
from .gate import RequestGate, check_keys, scope_for
from .headers import SecurityHeaders
from .models import Health
from .permissions import check_permission
from .request_log import RequestIds, configure_server_logs
from .v1 import create_v1_router
from .v2 import create_router
from .web import WEB_ROOT, add_web_app

_log = get_logger("api")


def create_app(
    settings: Settings | None = None,
    *,
    platform: Platform | None = None,
    links: LoginLinks | None = None,
    web_root: Path = WEB_ROOT,
) -> FastAPI:
    """Build the API. Tests pass their own ``platform``; production builds one from settings.

    ``links`` signs the local user in without a key: only for a server that nobody else can
    reach (``campaign-forge serve``). The web app is served if ``web_root`` has a build of it.

    Raises:
        ConfigurationError: if a key in ``CF_API_KEYS`` is too short.
    """
    if settings is None:  # started by uvicorn: this is the whole application
        settings = Settings()
        configure_server_logs(settings)
    check_keys(settings.api_key_values)  # before the platform opens its databases
    platform = platform or Platform(settings)
    scopes = {key: scope_for(key) for key in settings.api_key_values}
    requests = SlidingWindowLimiter(settings.api_rate_limit)
    run_starts = SlidingWindowLimiter(settings.api_run_limit)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not scopes and links is None and not platform.members.exist():
            _log.warning("CF_API_KEYS is not set: every /api/v1 endpoint will answer 401.")
        platform.webhooks.start()
        platform.connectors.start()
        yield
        platform.close()

    app = FastAPI(
        title="Campaign Forge API",
        version=__version__,
        description=(
            "Multi-agent marketing workflows over HTTP. Send `X-API-Key` with every request. "
            "Runs execute in the background: start one, then poll it. `/api/v1` starts and "
            "controls single runs. `/api/v2` keeps campaigns with the versions of their content, "
            "and also accepts the session cookie of the web app."
        ),
        lifespan=lifespan,
        dependencies=[Depends(check_permission)],  # of every route, whoever adds it
        docs_url=None,  # add_docs
        redoc_url=None,
    )
    app.state.platform = platform

    render = renderer(settings.secret_values())
    app.add_middleware(
        RequestGate,
        tenants=scopes,
        requests=requests,
        max_body_bytes=settings.api_max_body_bytes,
        render=render,
        browser=BrowserAccess(platform.sessions, tenants=scopes.values(), links=links),
    )
    app.add_middleware(SecurityHeaders, hsts_seconds=settings.api_hsts_seconds)
    # The last one added is the outermost, so the answers of the gate have an id too.
    app.add_middleware(RequestIds, log_requests=settings.log_format == "json")

    add_error_handlers(app, render, hsts_seconds=settings.api_hsts_seconds)

    @app.get("/health", response_model=Health, tags=["system"])
    def health() -> Health:
        """Liveness: the process is up. Needs no key."""
        return Health(version=__version__)

    app.include_router(create_v1_router(platform, settings, run_starts))
    app.include_router(create_router(platform, run_starts))
    add_docs(app)
    add_web_app(app, web_root)
    return app
