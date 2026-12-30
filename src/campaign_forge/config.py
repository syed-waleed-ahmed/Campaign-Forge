"""Application configuration.

Settings are loaded from environment variables and an optional ``.env`` file.
Importing this module has **no side effects**: nothing is validated until a
:class:`Settings` instance is created, and a missing API key only raises when a
key is actually needed. This keeps the package safe to import in tests and
tooling that never talks to a model provider.

Long-lived processes (a web UI or API server) should build a fresh
:class:`Settings` per session or request. The cached :func:`get_settings` exists
for one-shot CLI use and backwards compatibility; see :func:`reload_settings`.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
)
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from .exceptions import ConfigurationError

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
# Verified live on 2026-11-10 (ADR-028).
DEFAULT_MODEL = "qwen/qwen3.8-27b"
MAX_WORKERS = 64
_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_PROVIDER_NAME_PATTERN = r"^[a-z][a-z0-9_-]*$"

# Settings fields that hold secrets, in the order they are searched for redaction.
SECRET_FIELDS: tuple[str, ...] = (
    "groq_api_key",
    "openai_api_key",
    "gemini_api_key",
    "mistral_api_key",
    "cloudflare_api_token",
    "tavily_api_key",
    "api_keys",
    "webhook_secret",
    "webhook_url",
    "buffer_api_key",
    "brevo_api_key",
)


def _comma_list(raw: str) -> tuple[str, ...]:
    """The parts of a comma-separated setting: trimmed, no blanks, no repeats, in order."""
    return tuple(dict.fromkeys(part.strip() for part in raw.split(",") if part.strip()))


class AgentRoute(BaseModel):
    """Per-agent (or per-run) provider overrides. Unset fields fall through to defaults."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str | None = Field(default=None, pattern=_PROVIDER_NAME_PATTERN)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, gt=0, le=32_000)


class Settings(BaseSettings):
    """Runtime configuration for Campaign Forge.

    Values are resolved (in priority order) from constructor arguments,
    environment variables, then a ``.env`` file. Provider-agnostic knobs use the
    ``CF_`` prefix (e.g. ``CF_MODEL``); the API keys keep their conventional
    unprefixed names so existing setups keep working.
    """

    model_config = SettingsConfigDict(
        env_prefix="CF_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,  # allow Settings(groq_api_key=...) as well as the env alias
    )

    # --- Authentication (held as SecretStr so they never appear in reprs) ---
    groq_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("GROQ_API_KEY", "CF_GROQ_API_KEY"),
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_API_KEY", "CF_OPENAI_API_KEY"),
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY", "CF_GEMINI_API_KEY"),
    )
    mistral_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("MISTRAL_API_KEY", "CF_MISTRAL_API_KEY"),
    )
    cloudflare_api_token: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("CLOUDFLARE_API_TOKEN", "CF_CLOUDFLARE_API_TOKEN"),
    )
    tavily_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("TAVILY_API_KEY", "CF_TAVILY_API_KEY"),
    )
    cloudflare_account_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("CLOUDFLARE_ACCOUNT_ID", "CF_CLOUDFLARE_ACCOUNT_ID"),
    )

    # --- Provider / model ---------------------------------------------------
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    temperature: float = Field(default=0.5, ge=0.0, le=2.0)
    max_tokens: int = Field(default=800, gt=0, le=32_000)
    provider: str | None = Field(default=None, pattern=_PROVIDER_NAME_PATTERN)
    provider_models: dict[str, str] = Field(default_factory=dict)
    agent_overrides: dict[str, AgentRoute] = Field(default_factory=dict)
    fallback_providers: str = ""
    free_only: bool = True
    #: Let the provider enforce the JSON Schema of an answer where it can (ADR-060).
    strict_schema: bool = True
    #: Per-provider limit on requests in flight, e.g. {"groq": 4} on a paid tier.
    provider_concurrency: dict[str, int] = Field(default_factory=dict)

    # --- Research tools -----------------------------------------------------
    research_tools: str = "wikipedia"

    # --- Resilience ---------------------------------------------------------
    request_timeout: float = Field(default=60.0, gt=0.0)
    max_retries: int = Field(default=4, ge=0, le=10)

    # --- Batch / scale ------------------------------------------------------
    max_workers: int = Field(default=4, ge=1, le=MAX_WORKERS)

    # --- Output / logging ---------------------------------------------------
    output_dir: Path = Path("outputs")
    runs_dir: Path = Path("outputs/runs")
    log_level: str = "INFO"
    #: ``json``: one JSON object per line, for a log collector (ADR-063).
    log_format: Literal["text", "json"] = "text"

    # --- Memory and persistence (ADR-031) -----------------------------------
    #: SQLite file holding brand profiles, campaign history and notes (and runs
    #: when ``run_store`` is ``sqlite``).
    memory_db: Path = Path("outputs/campaign_forge.db")
    run_store: Literal["json", "sqlite"] = "json"
    #: Remember completed CLI runs as searchable campaign history.
    memory_history: bool = True

    # --- Streamlit app ------------------------------------------------------
    #: ``demo``: simulated output, nothing stored on the server (the public default,
    #: ADR-008). ``local``: your configured provider, run store and memory.
    ui_mode: Literal["demo", "local"] = "demo"

    # --- API (ADR-034) ------------------------------------------------------
    #: Comma-separated API keys. Each key is its own tenant. Without keys, every
    #: protected endpoint answers 401: the API is closed by default.
    api_keys: SecretStr | None = None
    #: Requests per minute per key, and run starts per minute per key.
    api_rate_limit: int = Field(default=120, ge=1, le=10_000)
    api_run_limit: int = Field(default=10, ge=1, le=1_000)
    #: The largest request body, in bytes. Ten full sources take about 1.2 MB at most.
    api_max_body_bytes: int = Field(default=2_000_000, ge=1_000, le=100_000_000)
    #: Background runs executing at once in one API process.
    api_max_active_runs: int = Field(default=4, ge=1, le=64)

    # --- Webhook for approved texts (ADR-064) -------------------------------
    #: Where approved texts are sent. Unset: nowhere. It is a secret, because many services
    #: put a token into the address.
    webhook_url: SecretStr | None = None
    #: Signs every message: ``whsec_`` and 24 to 64 random bytes in base64.
    webhook_secret: SecretStr | None = None
    #: Comma-separated hosts that may be on this computer or in a private network.
    webhook_private_hosts: str = ""
    #: Send a text in the moment it is approved, and not only when a person asks for it.
    webhook_on_approval: bool = False

    # --- Buffer and Brevo (ADR-070) -----------------------------------------
    #: Approved posts can go to the channels of this Buffer account, as drafts or for the time
    #: that a person chose. Unset: there is no control for it.
    buffer_api_key: SecretStr | None = None
    #: Approved emails can go to this Brevo account, always as drafts.
    brevo_api_key: SecretStr | None = None

    # --- Results from Google Analytics (ADR-074) ----------------------------
    #: The number of the property. Unset: nobody is asked.
    ga4_property_id: str = ""
    #: The path of the service account's JSON key. The key itself is in no setting.
    ga4_key_file: str = ""

    # --- Public demo: live mode (ADR-037) -----------------------------------
    #: Offer live runs on the deployment's own Groq key (the owner's). Off by
    #: default: the owner opts in, and every cap below applies.
    live_owner_key: bool = False
    #: Offer live runs on a visitor's own Groq key, held in their session only.
    live_visitor_keys: bool = True
    #: Owner-key live runs one browser session may start.
    live_session_runs: int = Field(default=3, ge=0, le=100)
    #: Owner-key live runs per UTC day in one app process (4 x 25 calls is Groq's free
    #: 100 requests per day, ADR-038; 4 x 30,000 tokens stays under its 200,000).
    live_daily_runs: int = Field(default=4, ge=0, le=1_000)
    #: Live runs executing at once in one app process, whichever key they use.
    live_concurrent_runs: int = Field(default=2, ge=1, le=16)
    #: Per-run ceilings for every live run (the plan's own budget applies if lower).
    live_run_calls: int = Field(default=25, ge=1, le=1_000)
    live_run_tokens: int = Field(default=30_000, ge=1, le=1_000_000)
    live_run_seconds: float = Field(default=1_200.0, gt=0.0, le=86_400.0)

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            upper = value.upper()
            if upper not in _VALID_LOG_LEVELS:
                raise ValueError(
                    f"Invalid log level {value!r}; choose one of {sorted(_VALID_LOG_LEVELS)}."
                )
            return upper
        return value

    @property
    def api_key(self) -> str:
        """Return the v1 API key (Groq, else OpenAI).

        Raises:
            ConfigurationError: if neither ``GROQ_API_KEY`` nor ``OPENAI_API_KEY``
                is set.
        """
        key = self.secret("groq_api_key") or self.secret("openai_api_key")
        if not key:
            raise ConfigurationError(
                "No API key found. Set GROQ_API_KEY (or OPENAI_API_KEY) in your "
                "environment or .env file. See .env.example for details."
            )
        return key

    def secret(self, field_name: str) -> str | None:
        """Return the plain value of a secret field, or ``None`` when it is unset or empty."""
        if field_name not in SECRET_FIELDS:
            raise ValueError(f"{field_name!r} is not a secret field.")
        value: SecretStr | None = getattr(self, field_name)
        if value is None:
            return None
        plain = value.get_secret_value()
        return plain or None

    def secret_values(self) -> tuple[str, ...]:
        """Every configured secret, for log redaction (each API key separately too)."""
        values = [self.secret(name) for name in SECRET_FIELDS]
        return tuple(v for v in [*values, *self.api_key_values] if v)

    @property
    def api_key_values(self) -> tuple[str, ...]:
        """The keys in ``CF_API_KEYS``."""
        return _comma_list(self.secret("api_keys") or "")

    @property
    def webhook_private_host_names(self) -> tuple[str, ...]:
        """The hosts in ``CF_WEBHOOK_PRIVATE_HOSTS``, in lower case."""
        return _comma_list(self.webhook_private_hosts.lower())

    @property
    def runs_location(self) -> Path:
        """Where runs are stored: the SQLite file, or the folder with one JSON file per run."""
        return self.memory_db if self.run_store == "sqlite" else self.runs_dir

    @property
    def research_tool_names(self) -> tuple[str, ...]:
        """The tools in ``CF_RESEARCH_TOOLS``. None of them: research tools are off."""
        return _comma_list(self.research_tools.lower())

    @property
    def fallback_provider_names(self) -> tuple[str, ...]:
        """The providers in ``CF_FALLBACK_PROVIDERS``, in the order they are tried."""
        return _comma_list(self.fallback_providers.lower())


class _IsolatedSettings(Settings):
    """Settings that read no environment variable, ``.env`` file or secrets directory."""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)


def isolated_settings(**values: Any) -> Settings:
    """Settings built only from ``values`` and the defaults, never from the environment.

    The public demo's live sessions use this, so a visitor's run can never reach
    the deployment's other keys, fallback providers or routing overrides (ADR-037).

    Raises:
        ConfigurationError: if a value is invalid.
    """
    try:
        return _IsolatedSettings(**values)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid settings:\n{exc}") from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a process-wide cached :class:`Settings` instance (CLI convenience)."""
    return Settings()


def reload_settings() -> Settings:
    """Discard the cached settings and re-read the environment."""
    get_settings.cache_clear()
    return get_settings()


def apply_overrides(settings: Settings, overrides: Mapping[str, Any]) -> Settings:
    """Return a copy of ``settings`` with ``overrides`` applied **and validated**.

    ``model_copy(update=...)`` skips validation, which let invalid CLI values
    (e.g. ``--workers -1``) through. This helper re-validates the merged values.

    Raises:
        ConfigurationError: if any override is invalid.
    """
    if not overrides:
        return settings
    data = settings.model_dump()
    data.update(overrides)
    try:
        validated = Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid setting override:\n{exc}") from exc
    # Copy only the validated override values so ``model_fields_set`` keeps
    # recording which settings the user set explicitly.
    return settings.model_copy(update={name: getattr(validated, name) for name in overrides})
