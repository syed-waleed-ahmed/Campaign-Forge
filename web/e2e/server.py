"""The real server for the browser tests, with the offline demo in the place of a model.

``python server.py PORT FOLDER [WEBHOOK [SERVICES]]`` keeps all its data in ``FOLDER``, and sends
approved texts to the address ``WEBHOOK``, if there is one. While a file ``hold``
exists there, every answer of the demo waits, so that a test can look at a run that is
going on.

With a port for ``SERVICES`` it is connected to a Buffer and a Brevo that run in this process, and
there is a campaign with posts and emails that no demo wrote: those of the demo cannot be planned.
"""

from __future__ import annotations

import base64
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

KEY = "browser-test-key-0123456789"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"the secret of the browser tests!").decode()


def connect(settings: Settings, engine: WorkflowEngine, port: int) -> Platform:
    sys.path.insert(0, str(Path(__file__).parents[2]))
    from tests.campaign_data import SOCIAL, campaign
    from tests.fake_services import FakeServices

    platform = Platform(settings, engine=engine, clients=FakeServices(port).clients())
    posts = [{**SOCIAL["posts"][0], "platform": "LinkedIn", "day": day} for day in (1, 4, 11)]
    campaign(platform, scope=scope_for(KEY), social={**SOCIAL, "posts": posts})
    return platform


def main(port: int, folder: Path, webhook: str = "", services: int = 0) -> None:
    hold = folder / "hold"

    def respond(request: CompletionRequest) -> str:
        while hold.exists():
            time.sleep(0.05)
        return offline_responder(request)

    settings = isolated_settings(
        provider="fake",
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
    router.add_provider("fake", FakeProvider(respond))
    engine = WorkflowEngine(
        default_registry(),
        router,
        store=JsonFileRunStore(settings.runs_dir),
        tools=ToolBox([OfflineSearch()]),
    )
    platform = (
        connect(settings, engine, services) if services else Platform(settings, engine=engine)
    )
    uvicorn.run(
        create_app(settings, platform=platform), host="127.0.0.1", port=port, log_level="warning"
    )


if __name__ == "__main__":
    main(int(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:4], *map(int, sys.argv[4:]))
