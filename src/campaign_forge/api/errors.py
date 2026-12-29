"""The API's own error type and the per-minute limits that raise it."""

from __future__ import annotations

import math

from ..security.limits import SlidingWindowLimiter


class ApiError(Exception):
    """An error with an HTTP status, rendered in the API's error shape."""

    def __init__(
        self,
        status_code: int,
        error_type: str,
        message: str,
        *,
        details: list[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type
        self.message = message
        self.details = details or []
        self.headers = headers or {}


def rate_limited(limiter: SlidingWindowLimiter, retry_s: float, what: str) -> ApiError:
    return ApiError(
        429,
        "rate_limited",
        f"Too many {what}: the limit is {limiter.limit} per minute.",
        headers={"Retry-After": str(math.ceil(retry_s))},
    )


def enforce(limiter: SlidingWindowLimiter, key: str, what: str) -> None:
    """Count one event for ``key``; raise a 429 when it is over the limit."""
    retry = limiter.check(key)
    if retry is not None:
        raise rate_limited(limiter, retry, what)
