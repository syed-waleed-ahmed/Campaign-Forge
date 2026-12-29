"""The engine every interface builds from settings (CLI, web app in local mode, API).

With ``CF_PROVIDER=fake`` every agent is answered by the deterministic offline
responder and research uses the simulated search: a key-free, network-free
demonstration whose output is labeled simulated wherever it is shown.
"""

from __future__ import annotations

from ..config import Settings, isolated_settings
from ..evaluation.offline import OfflineSearch, offline_responder
from ..providers.fake import FakeProvider
from ..providers.router import ProviderRouter
from ..tools import ToolBox, build_toolbox
from .engine import WorkflowEngine
from .run_log import level_for, run_logger
from .store import InMemoryRunStore, JsonFileRunStore, RunStore, SqliteRunStore
from .templates import default_registry


def build_engine(settings: Settings) -> WorkflowEngine:
    """Built-in plus plugin agents, the configured provider, and the configured run store."""
    router = ProviderRouter(settings)
    if router.simulated:
        router.add_provider("fake", FakeProvider(offline_responder))
        tools = ToolBox([OfflineSearch()])
    else:
        tools = build_toolbox(settings)
    store: RunStore = (
        SqliteRunStore(settings.memory_db)
        if settings.run_store == "sqlite"
        else JsonFileRunStore(settings.runs_dir)
    )
    registry = default_registry(load_plugins=True, critic=settings.critic)
    engine = WorkflowEngine(registry, router, store=store, tools=tools)
    engine.events.subscribe(run_logger(level_for(settings.log_format)))
    return engine


def live_engine(settings: Settings) -> WorkflowEngine:
    """The public demo's live engine (ADR-037): the settings' provider and research tools,
    built-in agents only (no plugins), and runs kept in memory (nothing on the server)."""
    return WorkflowEngine(
        default_registry(critic=settings.critic),
        ProviderRouter(settings),
        store=InMemoryRunStore(),
        tools=build_toolbox(settings),
    )


def simulated_engine() -> WorkflowEngine:
    """A key-free, network-free engine: the offline responder, simulated search, runs kept
    in memory (the web app's demo mode and offline benchmarks)."""
    # Isolated: an override in the environment (CF_AGENT_OVERRIDES) could route an agent
    # to a real provider, with the deployment's key.
    settings = isolated_settings(provider="fake")
    router = ProviderRouter(settings)
    router.add_provider("fake", FakeProvider(offline_responder))
    return WorkflowEngine(
        default_registry(), router, store=InMemoryRunStore(), tools=ToolBox([OfflineSearch()])
    )
