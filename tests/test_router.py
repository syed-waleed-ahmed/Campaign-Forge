"""Tests for provider routing: resolution precedence, FREE_ONLY policy, explicit fallback."""

from __future__ import annotations

from typing import Any

import pytest

from campaign_forge.config import DEFAULT_MODEL, AgentRoute, Settings
from campaign_forge.exceptions import (
    ConfigurationError,
    ProviderAuthError,
    ProviderError,
    ProviderNotAllowedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RateLimitedError,
)
from campaign_forge.providers import (
    CompletionRequest,
    FakeProvider,
    ModelClass,
    OpenAICompatibleProvider,
    ProviderRouter,
)


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {"_env_file": None, "groq_api_key": "gsk_" + "a" * 20}
    base.update(overrides)
    return Settings(**base)


def _request() -> CompletionRequest:
    return CompletionRequest.from_prompts("sys", "user")


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
def test_global_provider_inferred_from_base_url() -> None:
    assert ProviderRouter(_settings()).global_provider == "groq"
    custom = ProviderRouter(_settings(base_url="https://llm.example/v1", free_only=False))
    assert custom.global_provider == "custom"
    assert ProviderRouter(_settings(provider="gemini")).global_provider == "gemini"


def test_default_route_uses_v1_settings() -> None:
    route = ProviderRouter(_settings()).resolve("copywriter")
    assert (route.provider, route.model, route.temperature, route.max_tokens) == (
        "groq",
        DEFAULT_MODEL,
        0.5,
        800,
    )


def test_explicit_cf_model_wins_over_model_class_alias() -> None:
    router = ProviderRouter(_settings(model="my-model"))
    assert router.resolve("a", model_class=ModelClass.SMALL).model == "my-model"


def test_model_class_alias_used_when_model_not_explicit() -> None:
    router = ProviderRouter(_settings())
    assert router.resolve("a", model_class=ModelClass.SMALL).model == "qwen/qwen3.8-27b"
    assert router.resolve("a", model_class=ModelClass.STRONG).model == "openai/gpt-oss-120b"


def test_precedence_override_then_agent_config_then_preference() -> None:
    settings = _settings(
        agent_overrides={
            "writer": AgentRoute(provider="mistral", model="cfg-model", max_tokens=1500)
        },
        provider_models={"gemini": "gem-model", "mistral": "mis-model"},
    )
    router = ProviderRouter(settings)
    configured = router.resolve("writer")
    assert (configured.provider, configured.model, configured.max_tokens) == (
        "mistral",
        "cfg-model",
        1500,
    )
    overridden = router.resolve("writer", override=AgentRoute(provider="gemini", temperature=0.9))
    assert (overridden.provider, overridden.model, overridden.temperature) == (
        "gemini",
        "gem-model",  # the mistral-specific model must not leak to gemini
        0.9,
    )
    model_only = router.resolve("writer", override=AgentRoute(model="pinned"))
    assert (model_only.provider, model_only.model) == ("mistral", "pinned")
    preferred = router.resolve("other", provider_preference="gemini")
    assert (preferred.provider, preferred.model) == ("gemini", "gem-model")


def test_missing_model_for_non_global_provider_is_a_clear_error() -> None:
    router = ProviderRouter(_settings())
    with pytest.raises(ConfigurationError, match="CF_PROVIDER_MODELS"):
        router.resolve("a", provider_preference="cloudflare")


@pytest.mark.parametrize(
    "chosen",
    [
        {"provider": "mistral"},
        {"provider": "cloudflare"},
        {"provider": "openai", "free_only": False},
        {"base_url": "https://api.mistral.ai/v1"},  # the provider is inferred
    ],
)
def test_a_global_provider_without_a_model_never_gets_the_name_of_a_groq_model(
    chosen: dict[str, Any],
) -> None:
    settings = _settings(**chosen)
    name = ProviderRouter(settings).global_provider
    provider = FakeProvider("answer", name=name)
    router = ProviderRouter(settings, providers={name: provider})
    with pytest.raises(ConfigurationError, match=f"provider '{name}'. Set CF_PROVIDER_MODELS"):
        router.complete("a", _request())
    assert provider.requests == []  # refused before anything was sent

    for model in ({"model": "own"}, {"provider_models": {name: "own"}}):
        assert ProviderRouter(_settings(**chosen, **model)).resolve("a").model == "own"


def test_custom_global_endpoint_uses_cf_model() -> None:
    router = ProviderRouter(_settings(base_url="https://llm.example/v1", free_only=False))
    assert router.resolve("a").model == DEFAULT_MODEL


def test_configured_max_tokens() -> None:
    router = ProviderRouter(_settings(agent_overrides={"m": AgentRoute(max_tokens=1200)}))
    assert router.configured_max_tokens("m") == 1200
    assert router.configured_max_tokens("m", AgentRoute(max_tokens=99)) == 99
    assert router.configured_max_tokens("other") is None
    assert router.configured_max_tokens(None) is None


# --------------------------------------------------------------------------- #
# FREE_ONLY policy
# --------------------------------------------------------------------------- #
def test_free_only_refuses_paid_and_unknown_providers() -> None:
    router = ProviderRouter(_settings(provider_models={"openai": "gpt-x"}))
    with pytest.raises(ProviderNotAllowedError, match="FREE_ONLY"):
        router.resolve("a", provider_preference="openai")
    custom = ProviderRouter(_settings(base_url="https://llm.example/v1"))
    with pytest.raises(ProviderNotAllowedError):
        custom.resolve("a")


def test_free_only_can_be_disabled_deliberately() -> None:
    router = ProviderRouter(_settings(free_only=False, provider_models={"openai": "gpt-x"}))
    assert router.resolve("a", provider_preference="openai").provider == "openai"


# --------------------------------------------------------------------------- #
# Calls and fallback
# --------------------------------------------------------------------------- #
def test_complete_routes_and_tags_metadata() -> None:
    fake = FakeProvider("done")
    router = ProviderRouter(_settings(), providers={"groq": fake})
    response = router.complete("copywriter", _request())
    assert response.text == "done"
    sent = fake.requests[0]
    assert sent.model == DEFAULT_MODEL
    assert sent.metadata["agent"] == "copywriter"
    assert sent.max_tokens == 800 and sent.temperature == 0.5


def test_no_fallback_without_explicit_configuration() -> None:
    primary = FakeProvider(failures=[QuotaExhaustedError("daily cap", provider="groq")])
    router = ProviderRouter(_settings(), providers={"groq": primary})
    with pytest.raises(QuotaExhaustedError):
        router.complete("a", _request())


def test_quota_exhaustion_falls_back_visibly_when_configured() -> None:
    primary = FakeProvider(failures=[QuotaExhaustedError("daily cap", provider="groq")])
    backup = FakeProvider("from backup", name="mistral")
    settings = _settings(fallback_providers="groq, mistral", provider_models={"mistral": "mis"})
    router = ProviderRouter(settings, providers={"groq": primary, "mistral": backup})
    response = router.complete("a", _request())
    assert response.text == "from backup"
    assert response.fallback_from == "groq"
    assert backup.requests[0].model == "mis"


def test_unresolvable_or_failing_fallbacks_reraise_original() -> None:
    primary = FakeProvider(failures=[RateLimitedError("slow", retry_after=600)])
    failing_backup = FakeProvider(name="mistral", failures=[QuotaExhaustedError("also out")])
    settings = _settings(fallback_providers="gemini,mistral", provider_models={"mistral": "m"})
    router = ProviderRouter(settings, providers={"groq": primary, "mistral": failing_backup})
    with pytest.raises(RateLimitedError):  # gemini has no key -> skipped; mistral fails
        router.complete("a", _request())
    assert len(failing_backup.requests) == 1


@pytest.mark.parametrize("overload", [ProviderUnavailableError, ProviderTimeoutError])
def test_an_overloaded_provider_falls_back_visibly_when_configured(
    overload: type[ProviderError],
) -> None:
    """Gemini's free models answer HTTP 503, or not at all, while they are overloaded."""
    primary = FakeProvider(failures=[overload("high demand"), overload("high demand")])
    backup = FakeProvider("from backup", name="mistral")
    with pytest.raises(overload):  # not listed, so not used
        ProviderRouter(_settings(), providers={"groq": primary, "mistral": backup}).complete(
            "a", _request()
        )
    settings = _settings(fallback_providers="mistral", provider_models={"mistral": "m"})
    router = ProviderRouter(settings, providers={"groq": primary, "mistral": backup})
    response = router.complete("a", _request())
    assert (response.text, response.fallback_from) == ("from backup", "groq")
    assert backup.call_count == 1


def test_an_overload_with_the_backup_at_its_limit_pauses_instead_of_failing() -> None:
    primary = FakeProvider(failures=[ProviderUnavailableError("high demand")])
    busy = FakeProvider(name="mistral", failures=[RateLimitedError("slow", retry_after=600)])
    down = FakeProvider(name="gemini", failures=[ProviderUnavailableError("also down")])
    settings = _settings(
        fallback_providers="mistral,gemini", provider_models={"mistral": "m", "gemini": "g"}
    )
    router = ProviderRouter(settings, providers={"groq": primary, "mistral": busy, "gemini": down})
    with pytest.raises(RateLimitedError) as caught:  # the engine pauses on this error
        router.complete("a", _request())
    assert caught.value.retry_after == 600
    assert isinstance(caught.value.__cause__, ProviderUnavailableError)
    assert down.call_count == 1


def test_an_overload_without_a_working_backup_reports_the_first_provider() -> None:
    primary = FakeProvider(failures=[ProviderUnavailableError("first")])
    backup = FakeProvider(name="mistral", failures=[ProviderTimeoutError("second")])
    settings = _settings(fallback_providers="mistral", provider_models={"mistral": "m"})
    router = ProviderRouter(settings, providers={"groq": primary, "mistral": backup})
    with pytest.raises(ProviderUnavailableError, match="first"):
        router.complete("a", _request())


def test_auth_errors_do_not_trigger_fallback() -> None:
    primary = FakeProvider(failures=[ProviderAuthError("bad key")])
    backup = FakeProvider("unused", name="mistral")
    settings = _settings(fallback_providers="mistral", provider_models={"mistral": "m"})
    router = ProviderRouter(settings, providers={"groq": primary, "mistral": backup})
    with pytest.raises(ProviderAuthError):
        router.complete("a", _request())
    assert backup.call_count == 0


# --------------------------------------------------------------------------- #
# Provider construction
# --------------------------------------------------------------------------- #
def test_default_factory_builds_openai_compatible_provider_once() -> None:
    router = ProviderRouter(_settings())
    provider = router.provider("groq")
    assert isinstance(provider, OpenAICompatibleProvider)
    assert router.provider("groq") is provider


def test_the_requests_a_minute_of_the_settings_reach_the_provider() -> None:
    settings = _settings(
        provider="gemini",
        gemini_api_key="k" * 24,
        provider_requests_per_minute={"gemini": 150, "groq": 0},
    )
    router = ProviderRouter(settings)
    gemini, groq = router.provider("gemini"), router.provider("groq")
    assert isinstance(gemini, OpenAICompatibleProvider)
    assert isinstance(groq, OpenAICompatibleProvider)
    assert (gemini._per_minute, groq._per_minute) == (150, 0)
    plain = ProviderRouter(_settings(provider="gemini", gemini_api_key="k" * 24))
    built = plain.provider("gemini")
    assert isinstance(built, OpenAICompatibleProvider) and built._per_minute is None


def test_requests_a_minute_cannot_be_negative() -> None:
    with pytest.raises(ValueError, match="provider_requests_per_minute"):
        _settings(provider_requests_per_minute={"gemini": -1})


def test_default_factory_requires_a_key() -> None:
    router = ProviderRouter(_settings(provider_models={"gemini": "g"}))
    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        router.provider("gemini")


def test_default_factory_resolves_cloudflare_account_url() -> None:
    settings = _settings(
        cloudflare_api_token="t" * 20,
        cloudflare_account_id="acc-9",
        provider_models={"cloudflare": "@cf/model"},
    )
    provider = ProviderRouter(settings).provider("cloudflare")
    assert isinstance(provider, OpenAICompatibleProvider)
    assert "/accounts/acc-9/" in str(provider._client.base_url)


@pytest.mark.parametrize(
    ("provider", "key_field", "host"),
    [
        ("groq", "groq_api_key", "api.groq.com"),
        ("gemini", "gemini_api_key", "generativelanguage.googleapis.com"),
        ("mistral", "mistral_api_key", "api.mistral.ai"),
        ("openai", "openai_api_key", "api.openai.com"),
    ],
)
def test_each_vendor_key_goes_only_to_its_own_vendor(
    provider: str, key_field: str, host: str
) -> None:
    """CF_PROVIDER alone selects the endpoint: the default address is Groq's, not the vendor's."""
    settings = _settings(provider=provider, model="m", free_only=False, **{key_field: "k" * 24})
    built = ProviderRouter(settings).provider(provider)
    assert isinstance(built, OpenAICompatibleProvider)
    assert built._client.base_url.host == host
    assert built._client.api_key == "k" * 24


def test_an_explicit_proxy_address_still_applies_to_the_chosen_vendor() -> None:
    settings = _settings(
        provider="gemini", model="m", gemini_api_key="k" * 24, base_url="https://proxy.example/v1"
    )
    built = ProviderRouter(settings).provider("gemini")
    assert isinstance(built, OpenAICompatibleProvider)
    assert built._client.base_url.host == "proxy.example"


def test_an_address_of_another_vendor_is_refused() -> None:
    clash = {"provider": "gemini", "gemini_api_key": "k" * 24}
    with pytest.raises(ConfigurationError, match="CF_BASE_URL"):
        ProviderRouter(_settings(**clash, base_url="https://api.mistral.ai/v1"))
    with pytest.raises(ConfigurationError, match="CF_BASE_URL"):
        ProviderRouter(_settings(**clash, base_url="https://api.groq.com/openai/v1"))
    # The simulated provider calls no address, so a leftover one does not matter.
    simulated = ProviderRouter(_settings(provider="fake", base_url="https://api.mistral.ai/v1"))
    assert simulated.simulated


def test_fake_profile_builds_fake_provider() -> None:
    router = ProviderRouter(_settings(provider="fake"))
    assert isinstance(router.provider("fake"), FakeProvider)
    assert router.complete("a", _request()).provider == "fake"


def test_custom_endpoint_uses_v1_key_when_allowed() -> None:
    router = ProviderRouter(_settings(base_url="https://llm.example/v1", free_only=False))
    provider = router.provider("custom")
    assert isinstance(provider, OpenAICompatibleProvider)
    assert str(provider._client.base_url).startswith("https://llm.example/v1")


def test_long_answers_route_past_a_per_request_output_cap() -> None:
    """On Groq, qwen3.8 allows 1,000 output tokens per request; gpt-oss-120b has no cap."""
    from campaign_forge.providers import ModelClass

    settings = Settings(_env_file=None, groq_api_key="gsk_" + "k" * 30)  # type: ignore[call-arg]
    router = ProviderRouter(settings)
    standard = ModelClass.STANDARD
    assert router.resolve("x", model_class=standard, output_tokens=1000).model == "qwen/qwen3.8-27b"
    assert router.resolve("x", model_class=standard, output_tokens=1500).model == (
        "openai/gpt-oss-120b"
    )
    assert router.resolve("x", model_class=standard).model == "qwen/qwen3.8-27b"  # 800 default

    pinned = Settings(  # type: ignore[call-arg]
        _env_file=None, groq_api_key="gsk_" + "k" * 30, provider_models={"groq": "qwen/qwen3.8-27b"}
    )
    assert ProviderRouter(pinned).resolve("x", output_tokens=4000).model == "qwen/qwen3.8-27b"
    explicit = Settings(_env_file=None, groq_api_key="gsk_" + "k" * 30, model="my-model")  # type: ignore[call-arg]
    assert ProviderRouter(explicit).resolve("x", output_tokens=4000).model == "my-model"
    override = AgentRoute(model="qwen/qwen3.8-27b")
    assert router.resolve("x", override=override, output_tokens=4000).model == "qwen/qwen3.8-27b"


def test_complete_passes_the_answer_length_to_routing() -> None:
    from campaign_forge.providers import CompletionRequest, FakeProvider

    settings = Settings(_env_file=None, groq_api_key="gsk_" + "k" * 30)  # type: ignore[call-arg]
    fake = FakeProvider("ok", name="groq")
    router = ProviderRouter(settings, providers={"groq": fake})
    router.complete("social_media", CompletionRequest.from_prompts("s", "u", max_tokens=1500))
    router.complete("critic", CompletionRequest.from_prompts("s", "u", max_tokens=500))
    assert [r.model for r in fake.requests] == ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
