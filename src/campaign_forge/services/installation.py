"""What this installation is set to, for reading only.

The values come from the environment and ``.env``, and only a restart changes them. A key is
reported as set or not set: no part of it leaves this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from ..config import Settings
from ..core.agent import AgentSpec
from ..core.budget import BudgetLimits
from ..core.registry import AgentRegistry
from ..exceptions import ConfigurationError
from ..orchestration.templates import BUILTIN_TEMPLATES
from ..providers.profiles import BUILTIN_PROFILES, FAKE, ProviderProfile
from ..providers.router import ProviderRouter, ResolvedRoute


@dataclass(frozen=True)
class ProviderUse:
    """A provider that a model call can go to."""

    name: str
    display_name: str
    #: Its key is set, or it needs none.
    ready: bool
    #: It has a model for an agent without an entry of its own.
    has_model: bool
    #: ``CF_FREE_ONLY`` refuses it.
    refused: bool
    data_use_notice: str


@dataclass(frozen=True)
class ModelUse:
    """A model, and the agents that ask it first."""

    provider: str
    model: str
    agents: tuple[str, ...]


@dataclass(frozen=True)
class KeyState:
    setting: str
    used_for: str
    is_set: bool


@dataclass(frozen=True)
class RunBudget:
    """Where a run of a workflow stops."""

    workflow: str
    limits: BudgetLimits


@dataclass(frozen=True)
class Location:
    """Where the data and the settings are on this computer."""

    database: Path
    runs: Path
    env_file: Path


class Installation:
    def __init__(
        self, settings: Settings, router: ProviderRouter, *registries: AgentRegistry
    ) -> None:
        self._settings = settings
        self._router = router
        self._registries = registries

    @cached_property
    def provider(self) -> ProviderUse:
        """The provider that is asked first."""
        return self._use(self._router.profile(self._router.global_provider))

    @cached_property
    def fallbacks(self) -> tuple[ProviderUse, ...]:
        """The others, in the order they are tried. The offline demo has none."""
        if self._router.simulated:
            return ()
        names = self._settings.fallback_provider_names
        return tuple(
            self._use(BUILTIN_PROFILES[name])
            for name in names
            if name in BUILTIN_PROFILES and name != self._router.global_provider
        )

    @cached_property
    def _routes(self) -> tuple[tuple[ModelUse, ...], tuple[str, ...]]:
        """The model of every enabled agent as a run would choose it, and what is in the way."""
        agents: dict[tuple[str, str], list[str]] = {}
        problems: dict[str, None] = {}

        def route(spec: AgentSpec, avoid_model: str | None = None) -> ResolvedRoute | None:
            tokens = self._router.configured_max_tokens(spec.id) or spec.limits.max_tokens
            try:
                return self._router.resolve(
                    spec.id,
                    model_class=spec.model_class,
                    provider_preference=spec.provider,
                    output_tokens=tokens,
                    avoid_model=avoid_model,
                )
            except ConfigurationError as exc:
                problems[str(exc)] = None
                return None

        enabled = {
            spec.id: spec
            for registry in self._registries
            for spec in registry.specs()
            if registry.is_enabled(spec.id)
        }
        reviewed = _reviewed_agents()
        for spec in enabled.values():
            # A critic avoids the model of the text that it judges, so it can have two (ADR-059).
            writers = [
                route(enabled[name]) for name in reviewed.get(spec.id, ()) if name in enabled
            ]
            avoided = dict.fromkeys(writer.model for writer in writers if writer is not None)
            routes = [route(spec, model) for model in avoided] if avoided else [route(spec)]
            for use in dict.fromkeys((r.provider, r.model) for r in routes if r is not None):
                agents.setdefault(use, []).append(spec.name)
        models = tuple(
            ModelUse(provider, model, tuple(names)) for (provider, model), names in agents.items()
        )
        return models, tuple(problems)

    @property
    def models(self) -> tuple[ModelUse, ...]:
        return self._routes[0]

    @property
    def problems(self) -> tuple[str, ...]:
        """Why some agents have no model. A run that needs one of them would fail."""
        return self._routes[1]

    @cached_property
    def keys(self) -> tuple[KeyState, ...]:
        settings = self._settings
        providers = [
            KeyState(
                profile.api_key_env,
                profile.display_name,
                bool(settings.secret(profile.api_key_field)),
            )
            for profile in BUILTIN_PROFILES.values()
            if profile.api_key_field is not None
        ]
        return (
            *providers,
            KeyState("TAVILY_API_KEY", "Tavily search", bool(settings.secret("tavily_api_key"))),
            KeyState("CF_API_KEYS", "Access to this API", bool(settings.api_key_values)),
            KeyState(
                "CF_WEBHOOK_SECRET",
                "Signature of the webhook",
                bool(settings.secret("webhook_secret")),
            ),
            KeyState(
                "CF_BUFFER_API_KEY", "Posts to Buffer", bool(settings.secret("buffer_api_key"))
            ),
            KeyState("CF_BREVO_API_KEY", "Emails to Brevo", bool(settings.secret("brevo_api_key"))),
        )

    @cached_property
    def budgets(self) -> tuple[RunBudget, ...]:
        return tuple(
            RunBudget(info.name, info.build().limits) for info in BUILTIN_TEMPLATES.values()
        )

    @cached_property
    def location(self) -> Location:
        settings = self._settings
        return Location(
            database=settings.memory_db.resolve(),
            runs=settings.runs_location.resolve(),
            env_file=Path(".env").resolve(),
        )

    def _has_key(self, profile: ProviderProfile) -> bool:
        """Whether the router finds the credentials that it needs for this provider."""
        settings = self._settings
        if profile is FAKE:
            return True
        if profile.api_key_field is None:  # an endpoint of the user's own takes either key
            return bool(settings.secret("groq_api_key") or settings.secret("openai_api_key"))
        account = profile.account_id_field
        return bool(settings.secret(profile.api_key_field)) and (
            account is None or bool(getattr(settings, account))
        )

    def _has_model(self, profile: ProviderProfile) -> bool:
        try:
            self._router.resolve(provider_preference=profile.name)
        except ConfigurationError:
            return False
        return True

    def _use(self, profile: ProviderProfile) -> ProviderUse:
        refused = self._settings.free_only and not profile.free_tier
        return ProviderUse(
            name=profile.name,
            display_name=profile.display_name,
            ready=self._has_key(profile),
            has_model=refused or self._has_model(profile),
            refused=refused,
            data_use_notice=profile.data_use_notice,
        )


def _reviewed_agents() -> dict[str, list[str]]:
    """The agents whose texts each critic judges in the built-in workflows, by the critic."""
    found: dict[str, dict[str, None]] = {}
    for template in BUILTIN_TEMPLATES.values():
        for step in template.build().steps:
            if step.review is not None:
                found.setdefault(step.review.critic, {})[step.agent] = None
    return {critic: list(agents) for critic, agents in found.items()}
