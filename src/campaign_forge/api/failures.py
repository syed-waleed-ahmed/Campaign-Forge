"""Every failure in the API's one JSON shape, with the right status and no secret in it."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..exceptions import (
    CampaignForgeError,
    CapacityError,
    ConfigurationError,
    ConflictError,
    IncompleteBriefError,
    InvalidAddressError,
    InvalidEditError,
    NotFoundError,
    ProviderNotAllowedError,
    ResultSourceError,
    RunStateError,
    RunStoreError,
    ServiceError,
    SignInError,
    StorageError,
    TooManyAttemptsError,
    TooManyQuestionsError,
    UnclearDatesFileError,
    UnreadableFileError,
    WeakPasswordError,
    WorkflowValidationError,
)
from ..logging_config import get_logger
from ..security.redaction import redact
from .errors import ApiError
from .headers import DEFAULT_HEADERS, HSTS, https_only
from .models import ErrorResponse
from .request_log import REQUEST_ID_HEADER, request_id

Render = Callable[[ApiError], JSONResponse]

_CAPACITY_RETRY_S = 30

_log = get_logger("api")


def _status_for(exc: CampaignForgeError) -> tuple[int, str]:
    if isinstance(exc, NotFoundError):
        return status.HTTP_404_NOT_FOUND, "not_found"
    if isinstance(exc, WorkflowValidationError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_workflow"
    if isinstance(exc, InvalidEditError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_edit"
    if isinstance(exc, IncompleteBriefError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "incomplete_brief"
    if isinstance(exc, UnclearDatesFileError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "ambiguous_dates"
    if isinstance(exc, UnreadableFileError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "unreadable_file"
    if isinstance(exc, ResultSourceError):
        return status.HTTP_502_BAD_GATEWAY, "source_failed"
    if isinstance(exc, (TooManyAttemptsError, TooManyQuestionsError)):
        return status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited"
    if isinstance(exc, InvalidAddressError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_address"
    if isinstance(exc, WeakPasswordError):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, "weak_password"
    if isinstance(exc, SignInError):
        return status.HTTP_403_FORBIDDEN, "wrong_password"
    if isinstance(exc, ProviderNotAllowedError):
        return status.HTTP_403_FORBIDDEN, "provider_not_allowed"
    if isinstance(exc, ConfigurationError):
        return status.HTTP_400_BAD_REQUEST, "bad_request"
    if isinstance(exc, (RunStateError, ConflictError)):
        return status.HTTP_409_CONFLICT, "conflict"
    if isinstance(exc, CapacityError):
        return status.HTTP_503_SERVICE_UNAVAILABLE, "at_capacity"
    if isinstance(exc, ServiceError):
        return status.HTTP_502_BAD_GATEWAY, "service_error"
    if isinstance(exc, RunStoreError):
        return status.HTTP_500_INTERNAL_SERVER_ERROR, "unreadable_run"
    if isinstance(exc, StorageError):
        return status.HTTP_500_INTERNAL_SERVER_ERROR, "storage_error"
    return status.HTTP_400_BAD_REQUEST, "error"


def _headers_for(exc: CampaignForgeError) -> dict[str, str]:
    if isinstance(exc, CapacityError):
        return {"Retry-After": str(_CAPACITY_RETRY_S)}
    if isinstance(exc, (TooManyAttemptsError, TooManyQuestionsError)):
        return {"Retry-After": str(math.ceil(exc.retry_after))}
    return {}


def renderer(secrets: Sequence[str]) -> Render:
    """How an error is answered. No answer has one of the ``secrets``."""

    def render(exc: ApiError) -> JSONResponse:
        body = ErrorResponse.model_validate(
            {
                "error": {
                    "type": exc.error_type,
                    "message": redact(exc.message, secrets),
                    "details": [redact(d, secrets) for d in exc.details],
                    "request_id": request_id(),
                }
            }
        )
        headers = {REQUEST_ID_HEADER: request_id() or "", **exc.headers}
        return JSONResponse(body.model_dump(), status_code=exc.status_code, headers=headers)

    return render


def add_error_handlers(app: FastAPI, render: Render, *, hsts_seconds: int = 0) -> None:
    """Answer every failure through ``render``.

    ``hsts_seconds`` is that of the header middleware: the answer to an unexpected error
    passes no middleware, so it gets the headers here.
    """

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return render(exc)

    @app.exception_handler(CampaignForgeError)
    async def _domain_error(request: Request, exc: CampaignForgeError) -> JSONResponse:
        code, kind = _status_for(exc)
        details: list[str] = []
        if isinstance(exc, (WorkflowValidationError, InvalidEditError, IncompleteBriefError)):
            details = list(exc.problems)
        if isinstance(exc, UnclearDatesFileError):
            details = [exc.example]
        return render(ApiError(code, kind, str(exc), details=details, headers=_headers_for(exc)))

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', 'invalid')}"
            for e in exc.errors()
        ]
        invalid = ApiError(422, "invalid_request", "The request is not valid.", details=details)
        return render(invalid)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        kind = "not_found" if exc.status_code == 404 else "http_error"
        return render(ApiError(exc.status_code, kind, str(exc.detail)))

    @app.exception_handler(UnicodeEncodeError)
    @app.exception_handler(OverflowError)
    @app.exception_handler(RecursionError)
    async def _unusable(request: Request, exc: Exception) -> JSONResponse:
        """JSON can say half of an emoji, a number of 30 digits, and a list in 1,000 lists."""
        _log.warning("%s on %s %s", type(exc).__name__, request.method, request.url.path)
        problem = "a number that is too large, half of a character, or too many lists in lists"
        return render(ApiError(422, "invalid_request", f"The request has {problem}."))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        _log.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path)
        failure = ApiError(500, "internal_error", "Internal server error.")
        failure.headers.update(DEFAULT_HEADERS)  # this answer passes no middleware
        hsts = https_only(request.scope.get("scheme"), hsts_seconds)
        if hsts is not None:
            failure.headers[HSTS] = hsts
        return render(failure)
