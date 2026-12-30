"""What Buffer says about a post, and Brevo about an email, that was sent there from here
(ADR-075).

A number is there only if the service counted it. Everything else is left out with its reason,
because a 0 would look like a post that nobody saw. An answer of which a part is missing is
none: nobody could tell that part from a post without a number.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Literal, Protocol, TypeVar

from ..domain.delivery import Delivery, Destination
from ..domain.performance import Source
from ..exceptions import ResultSourceError, ServiceError
from ..tools.outgoing import InDoubtError, NotSentError
from .results_sources import Quota, duration

#: The pause before each further attempt. So many are made for one answer, not for one request.
_RETRY_AFTER_S = (1.0, 3.0)
#: No request leaves after that, because a person waits for the answer.
_LONGEST_S = 60.0
#: No post has more, and the database could not add it up.
_MAX_COUNT = 1e12

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

Reason = Literal[
    "not_out",
    "no_date",
    "reminder",
    "not_counted",
    "no_numbers",
    "gone",
    "hidden",
    "account_gone",
    "unknown",
]


@dataclass(frozen=True)
class Numbers:
    """What was counted for a post or an email since it went out."""

    #: When that was, as the service says.
    out_at: datetime
    #: The network of a post, as this app calls it, or "Email".
    channel: str
    impressions: int | None
    clicks: int | None

    @property
    def day(self) -> date:
        """In UTC, so that it is the same for everybody who looks at it."""
        return in_utc(self.out_at).date()


@dataclass(frozen=True)
class NoNumbers:
    """A post or an email that is left out, and why.

    * ``not_out``: it is a draft, or it waits. ``state`` is what the service calls that.
    * ``no_date``: it went out, or it is in the archive of the service (``state``), which
      does not say when it went out.
    * ``reminder``: Buffer reminded a person to publish it, and does not know if that was done.
    * ``not_counted``: it is out, and the service has not counted anything yet.
    * ``no_numbers``: it was counted, and nobody reports impressions or clicks above 0.
    * ``gone``: the service does not have it any more.
    * ``hidden``: Buffer does not show it to the key of this server.
    * ``account_gone``: its account is not in Buffer any more.
    * ``unknown``: it may be there. No answer said so when it was sent, so its id is not known.
    """

    reason: Reason
    channel: str
    state: str = ""


class Asking:
    """The requests that one answer takes."""

    def __init__(
        self,
        service: str,
        count: Callable[[], None],
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        """``count``: counts one request, or raises if it must not be made."""
        self._service = service
        self._count = count
        self._clock = clock
        self._sleep = sleep
        self._until = clock() + _LONGEST_S
        self._pauses = list(_RETRY_AFTER_S)

    def before(self) -> None:
        """Has to be called right before every request.

        Raises:
            ResultSourceError: if the answer takes too long.
            TooManyQuestionsError: if the service got too many requests from here.
        """
        if self._clock() >= self._until:
            raise ResultSourceError(
                f"{self._service} needed more than a minute, so nothing was taken from its "
                "answers. Try again later."
            )
        self._count()

    def again(self, request: Callable[[], _T]) -> _T:
        """Make a request, and make it again after a failure that can pass. Asking changes
        nothing at the service."""
        while True:
            try:
                return request()
            except ServiceError as exc:
                if not (_can_pass(exc) and self._pauses):
                    raise
                logger.info("%s is asked again: %s", self._service, exc.message)
            self._sleep(self._pauses.pop(0))


class PostReader(Protocol):
    """One service that posts or emails are sent to."""

    @property
    def id(self) -> Source: ...

    @property
    def name(self) -> str: ...

    @property
    def destination(self) -> Destination: ...

    @property
    def quota(self) -> Quota: ...

    @property
    def most(self) -> int:
        """How many posts or emails one answer is about."""

    def requests(self, sent: Sequence[Delivery]) -> int:
        """How many requests it takes at least to read these."""

    def read(self, sent: Sequence[Delivery], asking: Asking) -> list[Numbers | NoNumbers]:
        """What the service says about each of these, in their order.

        Raises:
            ServiceError, ResultSourceError, TooManyQuestionsError: if one of them cannot be
                read. There is no answer then.
        """


def no_answer(exc: ServiceError) -> ResultSourceError:
    """Why a service gave no answer, for the person who asked."""
    message = exc.message
    if isinstance(exc, NotSentError) and exc.pause_s:
        message += f" Ask again in {duration(exc.pause_s)}."
    elif isinstance(exc, NotSentError) or _can_pass(exc):
        message += " Try again later."
    return ResultSourceError(message, said=exc.said)


def count_of(value: float | None) -> int | None:
    """A number of a service, if something can be counted so often."""
    if value is None or not 0 <= value <= _MAX_COUNT or value != int(value):
        return None
    return int(value)


def in_utc(moment: datetime) -> datetime:
    """Both services write their moments in UTC, also one that does not name it."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _can_pass(exc: ServiceError) -> bool:
    """Whether the same request can have an answer in some seconds. A service that asks for a
    pause gets it from the person."""
    if isinstance(exc, NotSentError):
        return exc.http_status is None  # there was no connection
    return isinstance(exc, InDoubtError) and not exc.unreadable
