"""The real server for the browser tests, with the offline demo in the place of a model.

``python server.py PORT FOLDER [WEBHOOK [SERVICES]]`` keeps all its data in ``FOLDER``, and sends
approved texts to the address ``WEBHOOK``, if there is one. While a file ``hold``
exists there, every answer of the demo waits, so that a test can look at a run that is
going on.

With a port for ``SERVICES`` it is connected to a Buffer and a Brevo that run in this process, and
there is a campaign with posts and emails that no demo wrote: those of the demo cannot be planned.

``E2E_VISITS`` in the environment sets Google Analytics up, with a stand-in for Google that has
these visits: a list of ``[day, utm_campaign, utm_content, sessions, key events]``.

With ``E2E_PLANNER``, an answer of the planner, the demo passes for a real provider, because the
app offers no suggestion from the demo. It still runs on this computer only.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

import uvicorn

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.config import Settings, isolated_settings
from campaign_forge.evaluation.offline import OfflineSearch, offline_responder
from campaign_forge.orchestration.engine import WorkflowEngine
from campaign_forge.orchestration.store import JsonFileRunStore
from campaign_forge.orchestration.templates import default_registry
from campaign_forge.providers.base import CompletionRequest
from campaign_forge.providers.fake import FakeProvider
from campaign_forge.providers.router import ProviderRouter
from campaign_forge.services import Platform
from campaign_forge.tools import ToolBox
from campaign_forge.tools.google_analytics import GoogleAnalytics

KEY = "browser-test-key-0123456789"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"the secret of the browser tests!").decode()


def stand_ins() -> None:
    """Let the stand-ins of the Python tests be imported."""
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)


def google_analytics() -> GoogleAnalytics | None:
    if (visits := os.environ.get("E2E_VISITS")) is None:
        return None
    stand_ins()
    from tests.fake_google import PROPERTY, FakeGoogle, account

    google = FakeGoogle([tuple(visit) for visit in json.loads(visits)])
    return GoogleAnalytics(PROPERTY, account, transport=google.transport)


def connect(
    settings: Settings, engine: WorkflowEngine, port: int, analytics: GoogleAnalytics | None
) -> Platform:
    stand_ins()
    from tests.campaign_data import SOCIAL, campaign
    from tests.fake_services import FakeServices

    platform = Platform(
        settings,
        engine=engine,
        clients=FakeServices(port).clients(),
        google_analytics=analytics,
    )
    posts = [{**SOCIAL["posts"][0], "platform": "LinkedIn", "day": day} for day in (1, 4, 11)]
    campaign(platform, scope=scope_for(KEY), social={**SOCIAL, "posts": posts})
    return platform


def main(port: int, folder: Path, webhook: str = "", services: int = 0) -> None:
    hold = folder / "hold"

    planned = os.environ.get("E2E_PLANNER")
    provider = "groq" if planned else "fake"

    def respond(request: CompletionRequest) -> str:
        while hold.exists():
            time.sleep(0.05)
        if planned and request.metadata.get("agent") == "planner":
            return planned
        return offline_responder(request)

    settings = isolated_settings(
        provider=provider,
        groq_api_key="not-a-key" if planned else None,
        memory_db=folder / "memory.db",
        runs_dir=folder / "runs",
        api_keys=KEY,
        api_rate_limit=10_000,
        api_run_limit=1_000,
        webhook_url=webhook or None,
        webhook_secret=WEBHOOK_SECRET,
        webhook_private_hosts="127.0.0.1",
    )
    router = ProviderRouter(settings)
    router.add_provider(provider, FakeProvider(respond, name=provider))
    engine = WorkflowEngine(
        default_registry(),
        router,
        store=JsonFileRunStore(settings.runs_dir),
        tools=ToolBox([OfflineSearch()]),
    )
    analytics = google_analytics()
    platform = (
        connect(settings, engine, services, analytics)
        if services
        else Platform(settings, engine=engine, google_analytics=analytics)
    )
    uvicorn.run(
        create_app(settings, platform=platform), host="127.0.0.1", port=port, log_level="warning"
    )


if __name__ == "__main__":
    main(int(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:4], *map(int, sys.argv[4:]))
