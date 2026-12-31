"""Everything an interface can do with Campaign Forge, behind one object.

The API maps HTTP to these methods and back; nothing else. Every method that
touches runs, workflows or memory takes the caller's scope.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from ..config import Settings
from ..core.agent import AgentSpec
from ..domain.delivery import Delivery
from ..domain.scope import Scope
from ..evaluation.offline import OfflinePages
from ..exceptions import (
    CampaignForgeError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
    RegistryError,
    RunNotFoundError,
)
from ..memory.base import MemoryStore
from ..memory.sqlite import SqliteMemoryStore
from ..orchestration.definition import WorkflowDefinition
from ..orchestration.engine import WorkflowEngine
from ..orchestration.factory import build_engine
from ..orchestration.state import RunRecord
from ..orchestration.store import RunPage
from ..orchestration.templates import BUILTIN_TEMPLATES
from ..providers.profiles import BUILTIN_PROFILES
from ..storage import (
    AssistantStore,
    AudienceStore,
    BrandCheckStore,
    CampaignStore,
    Database,
    DeliveryStore,
    LearningStore,
    MemberStore,
    OptionStore,
    PerformanceStore,
    SessionStore,
    SourceStore,
    WorkflowStore,
)
from ..storage.run_links import RunLinks
from ..tools.fetch import PageReader, SafeFetcher
from ..tools.google_analytics import GoogleAnalytics
from .assistant import AssistantService
from .audiences import AudienceService
from .brand_check import BrandChecker
from .brand_draft import BrandDrafter
from .brands import BrandService
from .campaigns import CampaignService
from .catalog import CatalogEntry, WorkflowCatalog
from .connectors import Clients, ConnectorService
from .deliveries import delivery_page
from .facts import FactService
from .installation import Installation
from .launch import LaunchService
from .learning import LearningService
from .locks import RunLocks
from .manage import CampaignManager
from .members import MemberService, Tenants
from .plans import customize, tighten
from .publishing import PublishingService
from .refine import RefineService
from .results import ResultsService
from .results_ga4 import GoogleAnalyticsSource
from .results_posts import sent_sources
from .results_sources import ResultSources
from .reviews import ReviewService
from .run_views import RunViews
from .runs import RunService
from .sessions import SessionService
from .sources import SourceService
from .strategy import StrategyService
from .type_advice import TypeAdvisor
from .webhooks import ApprovedText, WebhookService


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    display_name: str
    free_tier: bool
    configured: bool
    allowed: bool
    is_global: bool
    default_model: str | None
    models: Mapping[str, str]
    data_use_notice: str


@dataclass(frozen=True)
class PlatformStatus:
    """The provider, the policy and the load of this process."""

    simulated: bool
    provider: str
    free_only: bool
    run_store: str
    research_tools: list[str]
    active_runs: int
    max_active_runs: int


@dataclass(frozen=True)
class Execution:
    """A run as an interface sees it: the checkpoint (if saved yet) plus live state."""

    run_id: str
    record: RunRecord | None
    running: bool
    error: str | None


@dataclass(frozen=True)
class RunOptions:
    """What a caller may change about a plan: skip optional steps, spend less."""

    skip_steps: tuple[str, ...] = ()
    max_llm_calls: int | None = None
    max_total_tokens: int | None = None
    max_wall_seconds: float | None = None


class Platform:
    def __init__(
        self,
        settings: Settings,
        *,
        engine: WorkflowEngine | None = None,
        memory: MemoryStore | None = None,
        background: bool = True,
        pages: PageReader | None = None,
        clients: Clients | None = None,
        google_analytics: GoogleAnalytics | None = None,
    ) -> None:
        self.settings = settings
        self.engine = engine or build_engine(settings)
        # Before the memory store, so that a backup shows the file as the last version left it.
        self._database = Database(settings.memory_db, secrets=settings.secret_values())
        self.sessions = SessionService(SessionStore(self._database))
        self.members = MemberService(MemberStore(self._database), self.sessions)
        self._own_memory: SqliteMemoryStore | None = None
        if memory is None:
            self._own_memory = SqliteMemoryStore(
                settings.memory_db, secrets=settings.secret_values()
            )
            memory = self._own_memory
        self.memory = memory
        locks = RunLocks.beside(settings.memory_db)
        self.runs = RunService(
            self.engine,
            memory,
            background=background,
            history=settings.memory_history,
            max_active=settings.api_max_active_runs,
            secrets=settings.secret_values(),
            locks=locks,
        )
        self.workflows = WorkflowCatalog(self.engine.registry, WorkflowStore(self._database))
        store = self._campaign_store = CampaignStore(self._database)
        self.reviews = ReviewService(self._database)
        sources = SourceStore(self._database)
        self.sources = SourceService(sources, store, self.engine.registry)
        self.campaigns = CampaignService(store, self.runs, self.reviews, sources)
        self.type_advice = TypeAdvisor(self.campaigns, self.runs)
        self.facts = FactService(self.campaigns, self.reviews)
        self._deliveries = DeliveryStore(self._database)
        self.webhooks = WebhookService(self._deliveries, settings, self._approved_text)
        self.launch = LaunchService(
            self.campaigns, store, self.reviews, on_approval=self.webhooks.approved
        )
        performance = PerformanceStore(self._database)
        self.results = ResultsService(performance, store)
        self.publishing = PublishingService(self.campaigns, self.results)
        tenants = Tenants(settings.api_key_values, self.members)
        clients = clients or Clients.configured(settings, alone=tenants.alone)
        self.connectors = ConnectorService(
            self._deliveries, clients, self._approved_text, self.publishing
        )
        ga4 = GoogleAnalyticsSource.configured(
            settings,
            performance,
            store,
            self.results,
            google_analytics,
            shared=tenants.shared,
        )
        sent = sent_sources(
            clients, self.connectors.channels, self._deliveries, performance, store, self.results
        )
        self.result_sources = ResultSources(
            [*([ga4] if ga4 else []), *sent], store, alone=tenants.alone
        )
        self.audiences = AudienceService(AudienceStore(self._database), self.campaigns)
        self.brands = BrandService(memory, store)
        # The offline demo reads no page: it needs no network, and nothing leaves the server.
        pages = pages or (OfflinePages() if self.simulated else SafeFetcher())
        self.brand_drafts = BrandDrafter(self.runs, pages)
        self.brand_checks = BrandChecker(BrandCheckStore(self._database), self.campaigns, self.runs)
        self.manager = CampaignManager(store, self.campaigns, self.runs)
        self.refine = RefineService(self.campaigns, store, OptionStore(self._database), self.runs)
        self.assistant = AssistantService(
            self.campaigns,
            self.facts,
            self.results,
            self.refine,
            AssistantStore(self._database),
            self.engine,
            lambda engine: RunService(
                engine,
                memory,
                background=background,
                history=False,
                max_active=settings.api_max_active_runs,
                secrets=settings.secret_values(),
                locks=locks,
            ),
        )
        self.learning = LearningService(
            LearningStore(self._database),
            self.engine.registry,
            self.brands,
            store,
            simulated=lambda: self.simulated,
        )
        links = RunLinks(self._database)
        self.run_views = RunViews(self.runs, links)
        self.strategy = StrategyService(self.campaigns, self.runs, store)
        self.installation = Installation(
            settings, self.engine.router, self.engine.registry, self.assistant.runs.engine.registry
        )

    def deliveries(
        self, scope: Scope, *, limit: int, before: str | None = None, campaign_id: str | None = None
    ) -> tuple[list[Delivery], str | None]:
        """What went to other programs and what waits, newest first, and where the next page
        starts."""
        return delivery_page(
            self._deliveries, scope, limit=limit, before=before, campaign_id=campaign_id
        )

    @property
    def simulated(self) -> bool:
        return self.engine.router.simulated

    def _approved_text(
        self, scope: Scope, campaign_id: str, item_id: str, version: int
    ) -> ApprovedText | None:
        """A version that a person approved for the brief and the brand as they are now, for
        another program."""
        text = self.campaigns.content(scope, campaign_id, item_id, version)
        if text.approval is None or text.outdated:
            return None
        campaign = self._campaign_store.get(scope, campaign_id)
        return ApprovedText(campaign, text, text.approval.approved_at)

    # ------------------------------------------------------------------ #
    # Agents
    # ------------------------------------------------------------------ #
    def agents(self) -> list[AgentSpec]:
        return self.engine.registry.specs()

    def agent(self, agent_id: str) -> AgentSpec:
        try:
            return self.engine.registry.spec(agent_id)
        except RegistryError:
            raise NotFoundError(f"Agent {agent_id!r} not found.") from None

    def agent_enabled(self, agent_id: str) -> bool:
        return self.engine.registry.is_enabled(agent_id)

    # ------------------------------------------------------------------ #
    # Workflows and runs
    # ------------------------------------------------------------------ #
    def workflow(self, scope: Scope, workflow_id: str) -> CatalogEntry:
        return self.workflows.get(scope, workflow_id)

    def list_workflows(self, scope: Scope) -> list[CatalogEntry]:
        return self.workflows.entries(scope)

    def save_workflow(self, scope: Scope, definition: WorkflowDefinition) -> CatalogEntry:
        return self.workflows.save(scope, definition)

    def run_workflow(
        self,
        scope: Scope,
        workflow_id: str,
        inputs: Mapping[str, BaseModel],
        options: RunOptions = RunOptions(),
    ) -> str:
        """Start ``workflow_id`` (built-in or the caller's own) with the caller's options.

        Raises:
            NotFoundError: unknown workflow.
            ConfigurationError: a step that cannot be skipped, or an input the
                workflow does not take.
            WorkflowValidationError: the plan is invalid.
            CapacityError: too many runs are executing.
        """
        definition = self.workflows.get(scope, workflow_id).definition
        accepted = set(definition.inputs) | set(definition.optional_inputs)
        unknown = sorted(set(inputs) - accepted)
        if unknown:
            raise ConfigurationError(
                f"Workflow {workflow_id!r} does not take: {', '.join(unknown)}."
            )
        limits = tighten(
            definition.limits,
            max_llm_calls=options.max_llm_calls,
            max_total_tokens=options.max_total_tokens,
            max_wall_seconds=options.max_wall_seconds,
        )
        plan = customize(definition, skip=options.skip_steps, limits=limits)
        return self.runs.start(plan, inputs, scope=scope)

    def start_campaign(
        self,
        scope: Scope,
        workflow_id: str,
        inputs: Mapping[str, BaseModel],
        options: RunOptions = RunOptions(),
    ) -> str:
        """A campaign is a built-in template run on a brief."""
        if workflow_id not in BUILTIN_TEMPLATES:
            known = ", ".join(sorted(BUILTIN_TEMPLATES))
            raise NotFoundError(f"Unknown campaign workflow {workflow_id!r}. Known: {known}.")
        return self.run_workflow(scope, workflow_id, inputs, options)

    def execution(self, scope: Scope, run_id: str) -> Execution:
        """The run in ``scope``; a run still starting is visible only to its own scope.

        Raises:
            RunNotFoundError: unknown in this scope.
        """
        record = self.runs.record(run_id, scope=scope)
        running = self.runs.is_running(run_id, scope=scope)
        error = self.runs.error(run_id, scope=scope)
        if record is None and not running and error is None:
            raise RunNotFoundError(f"Run {run_id!r} not found.")
        # The record is saved, so ``run_id`` is a name that the program made.
        running = running or (record is not None and self.runs.runs_elsewhere(run_id))
        return Execution(run_id, record, running, error)

    def executions(self, scope: Scope, *, limit: int | None = None, offset: int = 0) -> RunPage:
        return self.runs.runs(scope=scope, limit=limit, offset=offset)

    def resume(self, scope: Scope, run_id: str) -> None:
        self.runs.resume(run_id, scope=scope)

    def pause(self, scope: Scope, run_id: str) -> None:
        self.runs.pause(run_id, scope=scope)

    def cancel(self, scope: Scope, run_id: str) -> RunRecord:
        return self.runs.cancel(run_id, scope=scope)

    def delete_run(self, scope: Scope, run_id: str) -> None:
        """Delete the record of a run that belongs to no campaign, for good.

        The texts of a campaign say which run wrote them, so the record of such a run goes
        when the campaign is deleted, and not before.

        Raises:
            RunNotFoundError: unknown in this scope.
            ConflictError: if the run belongs to a campaign.
            RunStateError: while the run is executing, here or in another process.
        """
        report = self.run_views.report(scope, run_id)
        if report.campaign is not None:
            raise ConflictError(
                f"This run belongs to the campaign {report.campaign.name!r}. Its record goes "
                "when the campaign is deleted."
            )
        self.runs.delete(run_id, scope=scope)

    def approve(
        self,
        scope: Scope,
        run_id: str,
        step_id: str,
        *,
        approved: bool,
        comment: str = "",
        edited_data: Mapping[str, Any] | None = None,
    ) -> None:
        self.runs.approve(
            run_id,
            step_id,
            scope=scope,
            approved=approved,
            comment=comment,
            edited_data=edited_data,
        )

    # ------------------------------------------------------------------ #
    # Providers and status
    # ------------------------------------------------------------------ #
    def providers(self) -> list[ProviderInfo]:
        router = self.engine.router
        infos = []
        for profile in BUILTIN_PROFILES.values():
            try:
                router.ensure_allowed(profile)
                allowed = True
            except CampaignForgeError:
                allowed = False
            configured = profile.api_key_field is None or bool(
                self.settings.secret(profile.api_key_field)
            )
            infos.append(
                ProviderInfo(
                    name=profile.name,
                    display_name=profile.display_name,
                    free_tier=profile.free_tier,
                    configured=configured,
                    allowed=allowed,
                    is_global=profile.name == router.global_provider,
                    default_model=profile.default_model,
                    models=dict(profile.model_aliases),
                    data_use_notice=profile.data_use_notice,
                )
            )
        return infos

    def status(self) -> PlatformStatus:
        settings = self.settings
        return PlatformStatus(
            simulated=self.simulated,
            provider=self.engine.router.global_provider,
            free_only=settings.free_only,
            run_store=settings.run_store,
            # In simulated mode research uses the offline search, whatever is configured.
            research_tools=(
                ["offline_search"] if self.simulated else list(settings.research_tool_names)
            ),
            active_runs=self.runs.active_count(),
            max_active_runs=settings.api_max_active_runs,
        )

    def close(self, timeout: float = 5.0) -> None:
        self.runs.wait(timeout)
        self.assistant.runs.wait(timeout)
        self.webhooks.close(timeout)
        self.connectors.close(timeout)
        self._database.close()
        if self._own_memory is not None:
            self._own_memory.close()
