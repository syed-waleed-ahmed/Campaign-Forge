"""The real server for the browser tests, with the offline demo in the place of a model.

``python server.py PORT FOLDER`` keeps all its data in ``FOLDER``. While a file ``hold``
exists there, every answer of the demo waits, so that a test can look at a run that is
going on.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import uvicorn

from campaign_forge.api import create_app
from campaign_forge.config import isolated_settings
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


def main(port: int, folder: Path) -> None:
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
    )
    router = ProviderRouter(settings)
    router.add_provider("fake", FakeProvider(respond))
    engine = WorkflowEngine(
        default_registry(),
        router,
        store=JsonFileRunStore(settings.runs_dir),
        tools=ToolBox([OfflineSearch()]),
    )
    app = create_app(settings, platform=Platform(settings, engine=engine))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main(int(sys.argv[1]), Path(sys.argv[2]))
