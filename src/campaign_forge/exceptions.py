"""Exception hierarchy for Campaign Forge.

A single base exception (:class:`CampaignForgeError`) lets callers catch every
error this package raises, while the specific subclasses allow fine-grained
handling (e.g. treating configuration problems differently from transient API
failures).

Provider failures are normalised into :class:`ProviderError` subclasses so the
rest of the system can react to *what happened* (rate limited, quota exhausted,
bad credentials, ...) without knowing which vendor SDK raised it. Every
provider error is also an :class:`LLMError`, so v1 code that catches
``LLMError`` keeps working unchanged.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from .domain.usage import TokenUsage


class CampaignForgeError(Exception):
    """Base class for every error raised by Campaign Forge."""


class ConfigurationError(CampaignForgeError):
    """Raised when required configuration (e.g. an API key) is missing or invalid."""


class ProviderNotAllowedError(ConfigurationError):
    """Raised when a provider or model is refused by policy (e.g. ``FREE_ONLY`` mode)."""


class LLMError(CampaignForgeError):
    """Raised when the language-model provider fails after exhausting retries."""


class ProviderError(LLMError):
    """A normalised provider failure.

    Attributes:
        provider: Name of the provider profile that failed (``"unknown"`` if not known).
        retryable: Whether retrying the same request may succeed.
    """

    retryable: bool = False

    def __init__(self, message: str, *, provider: str = "unknown") -> None:
        self.provider = provider
        super().__init__(message)


class RateLimitedError(ProviderError):
    """A short-term rate limit (per minute / per second). Retrying later may succeed.

    Attributes:
        retry_after: Server-suggested delay in seconds, when one was supplied.
    """

    retryable = True

    def __init__(
        self, message: str, *, provider: str = "unknown", retry_after: float | None = None
    ) -> None:
        self.retry_after = retry_after
        super().__init__(message, provider=provider)


class QuotaExhaustedError(ProviderError):
    """A daily or monthly quota is used up. Retrying now is pointless; resume later.

    Attributes:
        resume_after: Server-suggested delay in seconds before capacity returns, if known.
    """

    def __init__(
        self, message: str, *, provider: str = "unknown", resume_after: float | None = None
    ) -> None:
        self.resume_after = resume_after
        super().__init__(message, provider=provider)


class ProviderAuthError(ProviderError):
    """Credentials were rejected or the account may not use the requested model."""


class ProviderBadRequestError(ProviderError):
    """The provider rejected the request itself (unknown model, invalid parameters, ...)."""


class ProviderTimeoutError(ProviderError):
    """The request timed out."""

    retryable = True


class ProviderUnavailableError(ProviderError):
    """Connection failure or a server-side (5xx) error."""

    retryable = True


class UnusableResponseError(ProviderError):
    """The provider answered, but the answer cannot be used. Its tokens are spent all the same.

    Attributes:
        usage: The tokens of the answer, or ``None`` when the provider did not report them.
    """

    def __init__(
        self, message: str, *, provider: str = "unknown", usage: TokenUsage | None = None
    ) -> None:
        self.usage = usage
        super().__init__(message, provider=provider)


class EmptyResponseError(UnusableResponseError):
    """The provider returned no choices or empty content."""


class TruncatedResponseError(UnusableResponseError):
    """The response was cut off at the token limit."""


class InvalidJsonError(UnusableResponseError):
    """The provider kept back an answer in JSON mode, because it was not valid JSON."""


class ContentFilteredError(UnusableResponseError):
    """The provider withheld the response because of a content filter."""


class AgentError(CampaignForgeError):
    """Raised when an individual agent cannot produce a usable result.

    Attributes:
        agent: Human-readable name of the agent that failed.
    """

    def __init__(self, agent: str, message: str) -> None:
        self.agent = agent
        super().__init__(f"[{agent}] {message}")


class OutputParsingError(AgentError):
    """Raised when an agent's raw model output cannot be parsed into the expected shape."""


class StepTimeoutError(AgentError):
    """Raised when a workflow step exceeds its time limit."""


class RegistryError(CampaignForgeError):
    """Raised for agent-registry problems (duplicate ids, unknown or disabled agents)."""


class BudgetExceededError(CampaignForgeError):
    """Raised when a run would exceed one of its hard limits.

    Attributes:
        limit: Which limit was hit (e.g. ``"llm_calls"``, ``"tokens"``, ``"wall_time"``).
    """

    def __init__(self, limit: str, message: str) -> None:
        self.limit = limit
        super().__init__(message)


class RunCancelledError(CampaignForgeError):
    """Raised when work is attempted after a run was cancelled."""


class WorkflowValidationError(ConfigurationError):
    """Raised when a workflow definition is invalid (structure, agents, inputs or limits).

    Attributes:
        problems: Every problem found, so all of them can be fixed in one pass.
    """

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("Invalid workflow:\n- " + "\n- ".join(problems))


class RunStateError(CampaignForgeError):
    """Raised for an illegal run-state transition or an operation the run's state forbids."""


class EditProblem(NamedTuple):
    """A rule that an edit breaks, and the field that breaks it."""

    #: The place in the data, such as ``emails.0.subject``. Empty: the text as a whole.
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path or 'the whole text'}: {self.message}"


class InvalidEditError(CampaignForgeError):
    """Raised when a person's edit of a deliverable breaks its contract. Nothing changed.

    Attributes:
        problems: Every problem found, so all of them can be fixed in one pass.
        fields: The same problems with their fields, for those that belong to one.
    """

    def __init__(self, problems: Sequence[str | EditProblem]) -> None:
        self.problems = [str(problem) for problem in problems]
        self.fields = tuple(p for p in problems if isinstance(p, EditProblem))
        super().__init__("The edit was not accepted:\n- " + "\n- ".join(self.problems))


class NotFoundError(CampaignForgeError):
    """Base class for an unknown run, workflow, agent, campaign, brand or memory document."""


class CapacityError(CampaignForgeError):
    """Raised when a limit on concurrent work is reached; retrying later may succeed."""


class LiveQuotaError(CapacityError):
    """Raised when a public live-mode cap is used up (per session or per day)."""


class RunNotFoundError(NotFoundError):
    """Raised when a run id is unknown in the given scope."""


class RunStoreError(CampaignForgeError):
    """Raised when a stored run cannot be read, for example because its file is damaged."""


class ToolError(CampaignForgeError):
    """Raised when a research tool cannot return evidence (network, policy, limits)."""


class ServiceError(CampaignForgeError):
    """Raised when a service that gets a post or an email did not do what it was asked.

    Attributes:
        message: What happened, and what a person can do.
        http_status: The status of its answer, if there was one.
        said: The words of the service. They may quote what was sent, so no log gets them.
    """

    def __init__(self, message: str, *, http_status: int | None = None, said: str = "") -> None:
        self.message = message
        self.http_status = http_status
        self.said = said
        super().__init__(f"{message} {said}".strip())


class StorageError(CampaignForgeError):
    """Raised when the campaign database cannot be used (locked, full, damaged, or written
    by a newer version), or when upgrading it failed. A failed upgrade changes nothing."""


class ConflictError(CampaignForgeError):
    """Raised when something changed since the caller read it, so a write is refused."""


class UnreadableFileError(CampaignForgeError):
    """Raised when an imported file cannot be understood. Nothing was saved."""


class UnclearDatesFileError(UnreadableFileError):
    """Raised when only the user can say how a file writes its dates.

    Attributes:
        example: One of its dates, such as ``03/04/2026``.
    """

    def __init__(self, message: str, *, example: str) -> None:
        super().__init__(message)
        self.example = example


class ResultSourceError(CampaignForgeError):
    """Raised when a service that was asked for results gives none. Nothing was saved.

    Attributes:
        message: Why, and what to do.
        said: The words of the service. They are for the person who asked, so no log gets them.
    """

    def __init__(self, message: str, *, said: str = "") -> None:
        self.message = message
        self.said = said
        super().__init__(f"{message} {said}".strip())


class TooManyQuestionsError(CampaignForgeError):
    """Raised when a service was asked for results too often. It was not asked again.

    Attributes:
        retry_after: The seconds until it may be asked again.
    """

    def __init__(self, message: str, retry_after: float) -> None:
        self.retry_after = retry_after
        super().__init__(message)


class InvalidAddressError(CampaignForgeError):
    """Raised when the address of a landing page is not one that people can open."""


class IncompleteBriefError(CampaignForgeError):
    """Raised when a plan is asked for a brief that still has gaps.

    Attributes:
        problems: Every field that is missing.
    """

    def __init__(self, missing: list[str]) -> None:
        self.problems = [f"{name}: missing" for name in missing]
        super().__init__("The brief is not complete: " + ", ".join(missing) + ".")


class MemoryStoreError(CampaignForgeError):
    """Raised when the memory store refuses an operation (limits, invalid records), or when
    its database cannot be used (locked, full, damaged)."""


class MemoryNotFoundError(MemoryStoreError, NotFoundError):
    """Raised when a brand or memory document is unknown in the given scope."""


class WeakPasswordError(CampaignForgeError):
    """Raised when a new password is too easy to guess. Nothing was saved."""


class SignInError(CampaignForgeError):
    """Raised when a person cannot be signed in. It never says whether the address, the
    password or both were wrong."""


class TooManyAttemptsError(CampaignForgeError):
    """Raised instead of comparing one more password for an address.

    Attributes:
        retry_after: Seconds until the next attempt.
    """

    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        super().__init__(
            "Too many attempts with this address. Try again in "
            f"{max(1, math.ceil(retry_after / 60))} minutes, or ask an owner for a new link."
        )
