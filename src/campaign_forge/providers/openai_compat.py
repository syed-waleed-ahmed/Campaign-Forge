"""The single provider implementation for every OpenAI-compatible endpoint.

What a caller can rely on:

* **Explicit, logged, bounded retries on transient failures only.** Transient
  means rate limits with a short wait, timeouts, connection errors and 5xx.
  Permanent errors fail fast.
* **Server retry hints are honoured,** up to a maximum backoff. A hint longer
  than that maximum (e.g. "try again in 7m") is not slept through: the error is
  raised so the caller can pause the run instead of blocking a thread.
* **Daily or monthly quota exhaustion is never retried.**
* **A hard per-request timeout.**
* **Fail-loud handling of empty, truncated or content-filtered responses.**
* **One error type.** Every vendor error becomes a
  :class:`~campaign_forge.exceptions.ProviderError`, with a redacted message, because
  some vendors echo part of the key back.
* **Token usage** is captured from each response.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    OpenAI,
    OpenAIError,
    PermissionDeniedError,
    RateLimitError,
    UnprocessableEntityError,
)
from pydantic import BaseModel
from tenacity import (
    RetryCallState,
    Retrying,
    before_sleep_log,
    stop_after_attempt,
    wait_exponential_jitter,
)
from tenacity import retry_if_exception as tenacity_retry_if_exception

from ..domain.usage import TokenUsage
from ..exceptions import (
    ConfigurationError,
    ContentFilteredError,
    EmptyResponseError,
    InvalidJsonError,
    ProviderAuthError,
    ProviderBadRequestError,
    ProviderError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuotaExhaustedError,
    RateLimitedError,
    TruncatedResponseError,
)
from ..logging_config import get_logger
from ..parsing import strip_reasoning
from ..security.redaction import redact
from .base import (
    BaseProvider,
    CompletionRequest,
    CompletionResponse,
    HealthStatus,
    ModelInfo,
)
from .pace import Pace
from .profiles import ProviderProfile
from .retry import retry_after_seconds
from .strict_schema import strict_schema

DEFAULT_MAX_BACKOFF_SECONDS = 60.0
#: Groq's error code when a model did not write valid JSON, or not what the schema asks for.
_GROQ_INVALID_JSON = "json_validate_failed"
#: What Groq adds to that code when the answer was cut off at the token limit.
_GROQ_CUT_OFF = "max completion tokens reached"
_CUT_OFF = (
    "Model response was truncated at the token limit. Increase CF_MAX_TOKENS "
    "(or this agent's max_tokens) and retry."
)


class OpenAICompatibleProvider(BaseProvider):
    """A resilient chat-completions client for one vendor profile."""

    def __init__(
        self,
        profile: ProviderProfile,
        *,
        model: str,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float = 0.5,
        max_tokens: int = 800,
        timeout: float = 60.0,
        max_retries: int = 4,
        max_backoff: float = DEFAULT_MAX_BACKOFF_SECONDS,
        client: OpenAI | None = None,
        max_concurrency: int | None = None,
        requests_per_minute: int | None = None,
        strict: bool = True,
    ) -> None:
        """Create a provider.

        Args:
            profile: The vendor profile (endpoint, quota patterns, notices).
            model: Default model id for requests that do not name one.
            api_key: Required unless ``client`` is injected.
            base_url: Overrides the profile's endpoint (e.g. a resolved Cloudflare URL).
            client: A pre-built OpenAI-compatible client. Tests inject a fake here.
            requests_per_minute: The requests a minute to send to a model at most, instead
                of what the profile says of the model. 0: as many as there are.
            strict: Let the provider enforce the schema of a contract, where the profile
                says that the model can.
        """
        if client is None and not api_key:
            raise ConfigurationError(
                f"No API key for {profile.display_name}. Set {profile.api_key_env or 'one'}."
            )
        self._profile = profile
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._max_retries = max_retries
        self._max_backoff = max_backoff
        self._strict = strict
        #: Contracts whose schema a model refused. They stay in plain JSON mode.
        self._refused: set[tuple[str, type[BaseModel]]] = set()
        self._secrets = (api_key,) if api_key else ()
        self._log = get_logger(f"providers.{profile.name}")
        self._fallback_wait = wait_exponential_jitter(initial=1.0, max=max_backoff)
        limit = max_concurrency or profile.max_concurrency
        # Bounds requests in flight (each attempt), never the backoff sleeps between them.
        self._slots = threading.BoundedSemaphore(limit) if limit else None
        self._per_minute = requests_per_minute
        #: The turns of the requests to each model. The provider counts them per model.
        self._paces: dict[str, Pace] = {}
        self._paces_lock = threading.Lock()
        # The SDK ships its own retry logic; disable it so this class is the
        # single source of truth for backoff and logging.
        self._client = client or OpenAI(
            api_key=api_key,
            base_url=base_url or profile.base_url,
            timeout=timeout,
            max_retries=0,
        )

    # ------------------------------------------------------------------ #
    # Provider protocol
    # ------------------------------------------------------------------ #
    @property
    def name(self) -> str:
        return self._profile.name

    @property
    def default_model(self) -> str:
        return self._model

    @property
    def profile(self) -> ProviderProfile:
        return self._profile

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Run one chat completion with bounded retries.

        If the provider refuses the schema of the contract, or cannot meet it, the same
        request goes out once more in plain JSON mode.

        Raises:
            ProviderError: (an ``LLMError``) on failure, already normalised.
        """
        model = request.model or self._model
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": (
                request.temperature if request.temperature is not None else self._temperature
            ),
            "max_tokens": self._token_limit(request, model),
        }
        if request.json_mode and self._profile.json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        schema = self._enforceable(request, model)
        if schema is not None:
            kwargs["response_format"] = schema
        extra = self._profile.params_for(kwargs["model"])
        if extra:
            kwargs["extra_body"] = extra

        attempts = 0

        def attempt() -> CompletionResponse:
            nonlocal attempts
            attempts += 1
            return self._send_in_turn(model, kwargs)  # each try is a request to the provider

        start = time.perf_counter()
        try:
            response = self._make_retrying()(attempt)
        except (ProviderBadRequestError, InvalidJsonError) as exc:
            if schema is None or not _about_the_format(exc):
                raise
            self._log.warning("%s; asking again in plain JSON mode", exc)
            kwargs["response_format"] = {"type": "json_object"}
            response = self._make_retrying()(attempt)
            if isinstance(exc, InvalidJsonError):
                # The first answer cost tokens too, and nobody said how many.
                lost = response.usage + TokenUsage.unreported()
                response = response.model_copy(update={"usage": lost})
            elif request.contract is not None:
                # Without the schema it works, so the schema was the reason. A model that only
                # failed to meet it this time may meet it the next time.
                self._refused.add((model, request.contract))
            schema = None
        return response.model_copy(
            update={
                "latency_s": time.perf_counter() - start,
                "attempts": attempts,
                "schema_enforced": schema is not None,
            }
        )

    def _token_limit(self, request: CompletionRequest, model: str) -> int:
        """The limit to send: the answer, and as much more as the model has room for.

        More is for its reasoning, and for a second try after a cut answer. It never makes a
        request too large, and it is never less than the answer unless the model's cap is.
        """
        profile = self._profile
        answer = request.max_tokens or self._max_tokens
        limit = answer + profile.reasoning_tokens_for(model) + request.extra_tokens
        whole = profile.request_cap_for(model)
        if whole is not None:
            # English has about four bytes for each token: this estimate is on the safe side.
            prompt = sum(len(m.content.encode()) for m in request.messages) // 3
            limit = max(answer, min(limit, whole - prompt))
        cap = profile.output_cap_for(model)
        if cap is not None and limit > cap:
            self._log.debug("Clamping max_tokens %d to %s's cap of %d", limit, model, cap)
            limit = cap
        return limit

    def _enforceable(self, request: CompletionRequest, model: str) -> dict[str, Any] | None:
        """The ``response_format`` with the contract's schema, where this model can enforce it."""
        contract = request.contract
        if (
            contract is None
            or not self._strict
            or model not in self._profile.strict_schema_models
            or (model, contract) in self._refused
        ):
            return None
        schema = strict_schema(contract)
        if schema is None:
            return None
        named = {"name": contract.__name__, "strict": True, "schema": schema}
        return {"type": "json_schema", "json_schema": named}

    def health_check(self) -> HealthStatus:
        """List models as a cheap reachability and credentials check."""
        start = time.perf_counter()
        try:
            self._client.models.list()
        except OpenAIError as exc:
            error = self._normalise(exc)
            return HealthStatus(
                provider=self.name,
                ok=False,
                latency_s=time.perf_counter() - start,
                detail=f"{type(error).__name__}: {error}",
            )
        return HealthStatus(
            provider=self.name, ok=True, latency_s=time.perf_counter() - start, detail="reachable"
        )

    def list_models(self) -> list[str]:
        """Model ids the endpoint reports as available to this key."""
        try:
            page = self._client.models.list()
        except OpenAIError as exc:
            raise self._normalise(exc) from exc
        return sorted(str(item.id) for item in page)

    def model_info(self) -> ModelInfo:
        return ModelInfo(
            provider=self.name,
            model=self._model,
            free_tier=self._profile.free_tier,
            json_mode=self._profile.json_mode,
            data_use_notice=self._profile.data_use_notice,
        )

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _send_in_turn(self, model: str, kwargs: dict[str, Any]) -> CompletionResponse:
        """Send one request when the provider takes one more for ``model`` this minute.

        The turn is taken with a slot in hand, right before the request goes: a request that
        took it first and then waited for a slot would start later than its turn says. The
        slot is free again while the request waits for its turn, so it holds up no request to
        another model.
        """
        pace = self._pace_of(model)
        if pace is None:
            with self._slot():
                return self._create_once(kwargs)
        while True:
            with self._slot():
                wait = pace.turn()
                if wait <= 0:
                    return self._create_once(kwargs)
            self._log.info(
                "%s takes %d requests a minute: this one waits %.0f seconds for its turn",
                model,
                pace.per_minute,
                wait,
            )
            time.sleep(wait)

    def _slot(self) -> contextlib.AbstractContextManager[object]:
        """One of the requests that the provider takes at a time, if it limits them."""
        return contextlib.nullcontext() if self._slots is None else self._slots

    def _pace_of(self, model: str) -> Pace | None:
        """The turns of the requests to ``model``, if the provider counts them by the minute."""
        limit = self._profile.requests_per_minute_for(model)
        if self._per_minute is not None:
            limit = self._per_minute
        if not limit:
            return None
        with self._paces_lock:
            pace = self._paces.get(model)
            if pace is None:
                pace = self._paces[model] = Pace(limit)
            return pace

    def _make_retrying(self) -> Retrying:
        """A fresh controller per request, so concurrent calls never share retry state."""
        return Retrying(
            stop=stop_after_attempt(self._max_retries + 1),
            wait=self._wait,
            retry=tenacity_retry_if_exception(self._should_retry),
            before_sleep=before_sleep_log(self._log, logging.WARNING),
            reraise=True,
        )

    def _should_retry(self, exc: BaseException) -> bool:
        if not isinstance(exc, ProviderError) or not exc.retryable:
            return False
        if isinstance(exc, RateLimitedError) and exc.retry_after is not None:
            # Do not block a worker thread for minutes: surface it so the run can pause.
            return exc.retry_after <= self._max_backoff
        return True

    def _wait(self, retry_state: RetryCallState) -> float:
        outcome = retry_state.outcome
        exc = outcome.exception() if outcome is not None else None
        if isinstance(exc, RateLimitedError) and exc.retry_after is not None:
            # A small buffer so we do not wake fractionally too early.
            return min(exc.retry_after + 0.5, self._max_backoff)
        return float(self._fallback_wait(retry_state))

    def _create_once(self, kwargs: dict[str, Any]) -> CompletionResponse:
        """One API call (the unit that is retried), with response validation."""
        try:
            response = self._client.chat.completions.create(**kwargs)
        except OpenAIError as exc:
            raise self._normalise(exc) from exc

        usage = _extract_usage(response)
        choices = getattr(response, "choices", None)
        if not choices:
            raise EmptyResponseError("Model returned no choices.", provider=self.name, usage=usage)
        choice = choices[0]
        # Inline reasoning is never kept: not shown, not stored, not parsed (no CoT in output).
        content = strip_reasoning(choice.message.content or "")
        finish_reason = getattr(choice, "finish_reason", None)
        if finish_reason == "content_filter":
            raise ContentFilteredError(
                "The provider withheld the response (content filter).",
                provider=self.name,
                usage=usage,
            )
        # A ``length`` finish reason means the model was cut off at the token
        # limit. The text looks fine but is truncated (and any JSON is likely
        # incomplete), so fail loudly rather than return a partial result. A
        # reasoning model can reach the limit before it writes any text at all.
        if finish_reason == "length":
            raise TruncatedResponseError(_CUT_OFF, provider=self.name, usage=usage)
        if not content:
            raise EmptyResponseError(
                "Model returned an empty response.", provider=self.name, usage=usage
            )
        return CompletionResponse(
            text=content,
            provider=self.name,
            model=str(getattr(response, "model", None) or kwargs["model"]),
            finish_reason=finish_reason,
            usage=usage,
        )

    def _normalise(self, exc: OpenAIError) -> ProviderError:
        """Map an SDK exception onto the provider-independent error hierarchy."""
        message = redact(str(exc), self._secrets)
        name = self.name
        prefix = f"{self._profile.display_name}: "
        lowered = message.lower()
        if _GROQ_INVALID_JSON in message:
            self._log.debug("%s%s", prefix, message)  # it has the answer, so not in the error
            if _GROQ_CUT_OFF in message:
                return TruncatedResponseError(_CUT_OFF, provider=name)
            return InvalidJsonError(f"{prefix}the model did not write valid JSON", provider=name)
        if "request too large" in lowered or "exceed the enforced limit" in lowered:
            return ProviderBadRequestError(
                f"{prefix}request too large for this model's limits. {message} Lower this "
                "agent's max_tokens (CF_AGENT_OVERRIDES) or the profile's max_output_tokens.",
                provider=name,
            )
        if isinstance(exc, RateLimitError) or (
            isinstance(exc, APIStatusError) and exc.status_code == 429
        ):
            hint = retry_after_seconds(exc)
            if self._profile.is_quota_message(message):
                return QuotaExhaustedError(
                    f"{prefix}quota exhausted. {message}", provider=name, resume_after=hint
                )
            return RateLimitedError(
                f"{prefix}rate limited. {message}", provider=name, retry_after=hint
            )
        if isinstance(exc, APITimeoutError):  # subclass of APIConnectionError: check first
            return ProviderTimeoutError(f"{prefix}request timed out.", provider=name)
        if isinstance(exc, APIConnectionError):
            return ProviderUnavailableError(f"{prefix}connection failed. {message}", provider=name)
        if isinstance(exc, (AuthenticationError, PermissionDeniedError)):
            return ProviderAuthError(f"{prefix}not authorised. {message}", provider=name)
        if isinstance(exc, (BadRequestError, NotFoundError, UnprocessableEntityError)):
            advice = ""
            if "model_not_found" in message or "does not exist" in message:
                advice = (
                    " The model may have been retired: list available models with "
                    "'python scripts/provider_smoke.py --live --models' and set CF_MODEL or "
                    "CF_PROVIDER_MODELS."
                )
            return ProviderBadRequestError(
                f"{prefix}request rejected. {message}{advice}", provider=name
            )
        if isinstance(exc, InternalServerError) or (
            isinstance(exc, APIStatusError) and exc.status_code >= 500
        ):
            return ProviderUnavailableError(f"{prefix}server error. {message}", provider=name)
        return ProviderError(f"{prefix}request failed. {message}", provider=name)


def _about_the_format(exc: ProviderError) -> bool:
    """Whether a refused request may pass without its schema: not when it was too large, or
    when the model does not exist."""
    cause = exc.__cause__
    status = cause.status_code if isinstance(cause, APIStatusError) else None
    return status in (400, 422) and "too large" not in str(exc)


def _extract_usage(response: object) -> TokenUsage:
    usage = getattr(response, "usage", None)
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    if isinstance(prompt, int) and isinstance(completion, int):
        return TokenUsage(prompt_tokens=prompt, completion_tokens=completion)
    return TokenUsage.unreported()
