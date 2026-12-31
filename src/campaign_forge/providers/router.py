"""Provider routing: which provider and model serves each agent, under which policy.

Each setting is resolved from the first source that defines it:

1. an explicit per-run override;
2. the agent's entry in ``CF_AGENT_OVERRIDES``;
3. the agent spec's provider preference;
4. the global provider (``CF_PROVIDER``, else inferred from ``CF_BASE_URL``).

The model is resolved the same way. After the overrides, it comes from
``CF_MODEL`` (when routing to the global provider), then ``CF_PROVIDER_MODELS``,
then the profile's alias for the agent's model class, then the profile default. A
built-in provider without any of these is refused before a request goes out.

Policy:

* **FREE_ONLY.** While ``CF_FREE_ONLY`` is true, only profiles marked free-tier
  eligible can run. Unknown endpoints are refused.
* **No silent substitution.** A fallback provider is tried only when it is listed
  in ``CF_FALLBACK_PROVIDERS``, only when the first provider is at a limit or gives
  no answer after its retries, and the response records ``fallback_from`` so the
  substitution is visible downstream.
* **A judge does not judge its own model's text.** A caller can name the model that
  wrote a text (``avoid_model``). While the model comes from the profile's defaults, another
  one of the same provider answers then, if there is one (ADR-059).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ..config import AgentRoute, Settings
from ..exceptions import (
    ConfigurationError,
    ProviderError,
    ProviderNotAllowedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RateLimitedError,
)
from ..logging_config import get_logger
from .base import CompletionRequest, CompletionResponse, ModelClass, Provider
from .openai_compat import OpenAICompatibleProvider
from .profiles import FAKE, ProviderProfile, custom_profile, get_profile, profile_for_base_url

ProviderFactory = Callable[[ProviderProfile, "ResolvedRoute"], Provider]

#: A run pauses on these and can go on later.
_LIMIT_ERRORS = (QuotaExhaustedError, RateLimitedError)
#: The provider still gave no answer after its retries, for example while it is overloaded.
_OUTAGE_ERRORS = (ProviderUnavailableError, ProviderTimeoutError)

#: Agent ids under this prefix also match the v1 override keys without it.
LEGACY_PREFIX = "legacy."


def same_model(first: str | None, second: str | None) -> bool:
    """Whether two ids name the same model, also at two providers (``openai/gpt-oss-120b``)."""
    if not first or not second:
        return False
    return first.rsplit("/", 1)[-1].casefold() == second.rsplit("/", 1)[-1].casefold()


@dataclass(frozen=True)
class ResolvedRoute:
    """The concrete provider, model and sampling parameters for one call."""

    provider: str
    model: str
    temperature: float
    max_tokens: int


class ProviderRouter:
    """Resolves routes, enforces policy and performs calls with explicit fallback."""

    def __init__(
        self,
        settings: Settings,
        *,
        providers: Mapping[str, Provider] | None = None,
        factory: ProviderFactory | None = None,
    ) -> None:
        """Create a router.

        Args:
            settings: Resolved settings (keys, defaults, overrides, policy).
            providers: Pre-built providers by profile name. Tests use this.
            factory: Builds a provider for a profile on first use (defaults to
                :class:`OpenAICompatibleProvider`).
        """
        self._settings = settings
        self._providers: dict[str, Provider] = dict(providers or {})
        self._factory = factory or self._default_factory
        self._lock = threading.Lock()
        self._log = get_logger("providers.router")
        inferred = profile_for_base_url(settings.base_url)
        self._global_profile = (
            get_profile(settings.provider)
            if settings.provider
            else inferred or custom_profile(settings.base_url)
        )
        # ``base_url`` defaults to Groq, so it counts only when somebody set it.
        self._base_url = settings.base_url if "base_url" in settings.model_fields_set else None
        if (
            self._base_url
            and inferred is not None
            and inferred is not self._global_profile
            and self._global_profile is not FAKE
        ):
            raise ConfigurationError(
                f"CF_BASE_URL is the address of {inferred.display_name}, but CF_PROVIDER is "
                f"{self._global_profile.name!r}: its key would go to the wrong company. "
                "Remove CF_BASE_URL, or set CF_PROVIDER to match it."
            )

    # ------------------------------------------------------------------ #
    # Resolution
    # ------------------------------------------------------------------ #
    @property
    def global_provider(self) -> str:
        return self._global_profile.name

    @property
    def simulated(self) -> bool:
        """Whether the configured provider is the simulated one (``CF_PROVIDER=fake``)."""
        return self._global_profile is FAKE

    @property
    def secret_values(self) -> tuple[str, ...]:
        """The configured secrets, for redacting messages (never for display)."""
        return self._settings.secret_values()

    def profile(self, name: str) -> ProviderProfile:
        if name == self._global_profile.name:
            return self._global_profile
        return get_profile(name)

    def add_provider(self, name: str, provider: Provider) -> None:
        """Use ``provider`` for profile ``name`` (e.g. an injected test or demo provider).

        Policy still applies: routes to ``name`` pass the FREE_ONLY check in :meth:`resolve`.
        """
        self.profile(name)  # must be a known profile
        with self._lock:
            self._providers[name] = provider

    def _configured(self, agent_id: str | None) -> AgentRoute | None:
        """The ``CF_AGENT_OVERRIDES`` entry for an agent.

        The v1 keys (``manager``, ``research``, ...) also apply to the engine's wrapped
        ``legacy.*`` agents, so existing v1 configuration keeps working.
        """
        if not agent_id:
            return None
        overrides = self._settings.agent_overrides
        configured = overrides.get(agent_id)
        if configured is None and agent_id.startswith(LEGACY_PREFIX):
            configured = overrides.get(agent_id[len(LEGACY_PREFIX) :])
        return configured

    def resolve(
        self,
        agent_id: str | None = None,
        *,
        model_class: ModelClass | None = None,
        provider_preference: str | None = None,
        override: AgentRoute | None = None,
        output_tokens: int | None = None,
        avoid_model: str | None = None,
    ) -> ResolvedRoute:
        """Resolve the route for an agent and enforce the FREE_ONLY policy.

        ``output_tokens`` is how long the answer may be. When the model would come
        from the profile's defaults and its per-request output cap is lower, the
        profile's strong model is used instead (same provider and tier), rather
        than truncating the answer (ADR-035). ``avoid_model`` works in the same way: the
        profile's next model answers instead of that one, if the profile has another (ADR-059).
        Explicitly configured models never change.

        Raises:
            ProviderNotAllowedError: if policy refuses the provider.
            ConfigurationError: if no model can be resolved.
        """
        settings = self._settings
        configured = self._configured(agent_id)
        layers = [layer for layer in (override, configured) if layer is not None]

        provider_name = next(
            (layer.provider for layer in layers if layer.provider),
            provider_preference or self._global_profile.name,
        )
        profile = self.profile(provider_name)
        self.ensure_allowed(profile)

        # A layer's model only applies to its own provider: switching provider in a
        # higher layer must not send one vendor's model id to another vendor.
        model = next(
            (
                layer.model
                for layer in layers
                if layer.model and layer.provider in (None, profile.name)
            ),
            None,
        )
        temperature = next(
            (layer.temperature for layer in layers if layer.temperature is not None),
            settings.temperature,
        )
        max_tokens = next(
            (layer.max_tokens for layer in layers if layer.max_tokens is not None),
            settings.max_tokens,
        )
        if model is None:
            model = self._default_model(profile, model_class)
            if model == profile.model_for(model_class) and not self._model_pinned(profile):
                tokens = output_tokens or max_tokens
                model = self._fit_output(profile, model, tokens, agent_id)
                if same_model(model, avoid_model):
                    model = self._other_model(profile, model, tokens)
        return ResolvedRoute(
            provider=profile.name, model=model, temperature=temperature, max_tokens=max_tokens
        )

    def _model_pinned(self, profile: ProviderProfile) -> bool:
        """Whether the user chose this provider's model (CF_PROVIDER_MODELS, or CF_MODEL)."""
        settings = self._settings
        if settings.provider_models.get(profile.name):
            return True
        return profile.name == self._global_profile.name and "model" in settings.model_fields_set

    def _fit_output(
        self, profile: ProviderProfile, model: str, output_tokens: int, agent_id: str | None
    ) -> str:
        cap = profile.output_cap_for(model)
        if cap is None or output_tokens <= cap:
            return model
        strong = profile.model_for(ModelClass.STRONG)
        if not strong or strong == model:
            return model
        strong_cap = profile.output_cap_for(strong)
        if strong_cap is not None and strong_cap < output_tokens:
            return model
        self._log.info(
            "%s may need %d output tokens; %s allows %d per request, so it uses %s.",
            agent_id or "request",
            output_tokens,
            model,
            cap,
            strong,
        )
        return strong

    @staticmethod
    def _other_model(profile: ProviderProfile, model: str, output_tokens: int) -> str:
        """The profile's next model that can answer in full, or ``model`` if it has no other."""
        for other in profile.model_aliases.values():
            cap = profile.output_cap_for(other)
            if not same_model(other, model) and (cap is None or output_tokens <= cap):
                return other
        return model

    def configured_max_tokens(
        self, agent_id: str | None, override: AgentRoute | None = None
    ) -> int | None:
        """The max_tokens explicitly configured for an agent, if any (not the global default)."""
        configured = self._configured(agent_id)
        for layer in (override, configured):
            if layer is not None and layer.max_tokens is not None:
                return layer.max_tokens
        return None

    def ensure_allowed(self, profile: ProviderProfile) -> None:
        """Raise if ``FREE_ONLY`` policy refuses ``profile``."""
        if self._settings.free_only and not profile.free_tier:
            raise ProviderNotAllowedError(
                f"{profile.display_name} is not free-tier eligible and FREE_ONLY mode is on. "
                "Choose a free provider, or set CF_FREE_ONLY=false to allow it deliberately."
            )

    def _default_model(self, profile: ProviderProfile, model_class: ModelClass | None) -> str:
        settings = self._settings
        is_global = profile.name == self._global_profile.name
        if is_global and "model" in settings.model_fields_set:
            return settings.model  # an explicit CF_MODEL wins for the global provider (v1)
        model = settings.provider_models.get(profile.name) or profile.model_for(model_class)
        if model:
            return model
        if profile.name == "custom":
            return settings.model  # v1 default for an endpoint of the user's own
        raise ConfigurationError(
            f"No model configured for provider {profile.name!r}. Set CF_PROVIDER_MODELS "
            f'(e.g. {{"{profile.name}": "<model-id>"}}) or a per-agent override.'
        )

    # ------------------------------------------------------------------ #
    # Calls
    # ------------------------------------------------------------------ #
    def provider(self, name: str, route: ResolvedRoute | None = None) -> Provider:
        """Return (building on first use) the provider instance for ``name``."""
        with self._lock:
            existing = self._providers.get(name)
            if existing is not None:
                return existing
            profile = self.profile(name)
            self.ensure_allowed(profile)
            built = self._factory(profile, route or self.resolve(provider_preference=name))
            self._providers[name] = built
            return built

    def complete(
        self,
        agent_id: str | None,
        request: CompletionRequest,
        *,
        model_class: ModelClass | None = None,
        provider_preference: str | None = None,
        override: AgentRoute | None = None,
        avoid_model: str | None = None,
    ) -> CompletionResponse:
        """Route and perform one completion, falling back only where configured."""
        route = self.resolve(
            agent_id,
            model_class=model_class,
            provider_preference=provider_preference,
            override=override,
            output_tokens=request.max_tokens,
            avoid_model=avoid_model,
        )
        try:
            return self._call(route, request, agent_id)
        except (*_LIMIT_ERRORS, *_OUTAGE_ERRORS) as primary_error:
            backup_limit: ProviderError | None = None
            for name in self._settings.fallback_provider_names:
                if name == route.provider:
                    continue
                try:
                    fallback_route = self.resolve(
                        agent_id,
                        model_class=model_class,
                        override=AgentRoute(provider=name),
                        output_tokens=request.max_tokens,
                        avoid_model=avoid_model,
                    )
                    self.provider(name, fallback_route)  # refuses a missing key
                except ConfigurationError as exc:
                    self._log.warning("Skipping fallback provider %r: %s", name, exc)
                    continue
                self._log.warning(
                    "Provider %r unavailable (%s); falling back to %r as configured.",
                    route.provider,
                    type(primary_error).__name__,
                    name,
                )
                try:
                    response = self._call(fallback_route, request, agent_id)
                except _LIMIT_ERRORS as exc:
                    backup_limit = backup_limit or exc
                    continue
                except _OUTAGE_ERRORS:
                    continue
                return response.model_copy(update={"fallback_from": route.provider})
            if backup_limit is not None and isinstance(primary_error, _OUTAGE_ERRORS):
                # An outage fails the step, a limit pauses the run: the backup can go on later.
                raise backup_limit from primary_error
            raise

    def _call(
        self, route: ResolvedRoute, request: CompletionRequest, agent_id: str | None
    ) -> CompletionResponse:
        metadata = dict(request.metadata)
        if agent_id:
            metadata.setdefault("agent", agent_id)
        routed = request.model_copy(
            update={
                "model": route.model,
                "temperature": (
                    request.temperature if request.temperature is not None else route.temperature
                ),
                "max_tokens": request.max_tokens or route.max_tokens,
                "metadata": metadata,
            }
        )
        return self.provider(route.provider, route).complete(routed)

    def _default_factory(self, profile: ProviderProfile, route: ResolvedRoute) -> Provider:
        settings = self._settings
        if profile is FAKE:
            from .fake import FakeProvider

            return FakeProvider(model=route.model)
        api_key = settings.secret(profile.api_key_field) if profile.api_key_field else None
        if profile.name == "custom":
            api_key = settings.api_key  # v1 behaviour for unrecognised endpoints
        if not api_key:
            raise ConfigurationError(
                f"No API key for {profile.display_name}. Set {profile.api_key_env}."
            )
        if (
            self._base_url
            and profile.name == self._global_profile.name
            and profile.account_id_field is None
        ):
            base_url = self._base_url
        else:
            account_id = (
                getattr(settings, profile.account_id_field) if profile.account_id_field else None
            )
            base_url = profile.resolve_base_url(account_id)
        return OpenAICompatibleProvider(
            profile,
            model=route.model,
            api_key=api_key,
            base_url=base_url,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            timeout=settings.request_timeout,
            max_retries=settings.max_retries,
            max_concurrency=settings.provider_concurrency.get(profile.name),
            requests_per_minute=settings.provider_requests_per_minute.get(profile.name),
            strict=settings.strict_schema,
        )
