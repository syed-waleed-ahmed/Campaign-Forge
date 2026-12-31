"""What the measuring scripts share: a few real calls, counted, paced and never more.

Every HTTP request counts, also a retry, because a free plan counts it too. At the limit
the script stops and reports what it has.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from openai import DefaultHttpxClient, OpenAI

from campaign_forge.config import Settings
from campaign_forge.providers import OpenAICompatibleProvider, ProviderProfile, ProviderRouter
from campaign_forge.providers.router import ResolvedRoute

#: Requests one run of a script may send.
MAX_REQUESTS = 40
#: Requests a minute. Groq allows more, but its small model may write only 1,000 tokens a
#: minute, and a request reserves most of them (measured on 2026-11-10).
PER_MINUTE = {"gemini": 12.0, "groq": 1.0}


class RequestLimitReached(BaseException):
    """The script has used its requests.

    Not an ``Exception``: the SDK would wrap that as a connection error, and it would be retried.
    """


class Gate:
    """Lets a request through when it is its turn, and none after the last one."""

    def __init__(
        self,
        per_minute: float,
        limit: int = MAX_REQUESTS,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.sent = 0
        self._gap = 60 / per_minute
        self._limit = limit
        self._sleep, self._clock = sleep, clock
        self._next = clock()
        self._lock = threading.Lock()

    def __call__(self, request: Any = None) -> None:
        with self._lock:
            if self.sent >= self._limit:
                raise RequestLimitReached(f"{self._limit} requests are used")
            self.sent += 1
            now = self._clock()
            wait = max(0.0, self._next - now)
            self._next = max(now, self._next) + self._gap
            if wait:
                self._sleep(wait)


def live_router(
    settings: Settings,
    provider: str,
    gate: Callable[[Any], None],
    *,
    retries: int = 2,
    **http_options: Any,
) -> ProviderRouter:
    """The router of the app for one provider, with ``gate`` before every request.

    No fallback: a comparison of two ways must not mix two providers. ``http_options`` go to
    the HTTP client (a test gives it a transport).
    """

    def build(profile: ProviderProfile, route: ResolvedRoute) -> OpenAICompatibleProvider:
        key = settings.secret(profile.api_key_field) if profile.api_key_field else None
        if not key:
            raise SystemExit(f"No key for {profile.display_name}: set {profile.api_key_env}.")
        field = profile.account_id_field
        client = OpenAI(
            api_key=key,
            base_url=profile.resolve_base_url(getattr(settings, field) if field else None),
            timeout=settings.request_timeout,
            max_retries=0,
            http_client=DefaultHttpxClient(event_hooks={"request": [gate]}, **http_options),
        )
        return OpenAICompatibleProvider(
            profile,
            model=route.model,
            api_key=key,
            client=client,
            temperature=settings.temperature,
            max_retries=retries,
            # The gate lets fewer through than the provider takes, and counts them too.
            requests_per_minute=0,
            strict=settings.strict_schema,
        )

    chosen = settings.model_copy(update={"provider": provider, "fallback_providers": ""})
    return ProviderRouter(chosen, factory=build)
