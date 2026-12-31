"""Results that a service is asked for instead of a file: look first, then save (ADR-074).

Nothing asks by itself. A person asks, sees what would come in and what is left out, and accepts
it. What is saved is what was shown: an answer is held for a while, and if it is not held any
more, the service is asked again and has to say the same.

What all services share is here. Each of them is a :class:`ResultSource`: Google Analytics counts
the visits of days (:mod:`.results_ga4`), and Buffer and Brevo give the totals of the posts and
emails that were sent to them (:mod:`.results_posts`).
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol, TypeVar

from ..domain.campaign import Campaign
from ..domain.performance import PerformanceImport, Source
from ..domain.scope import Scope
from ..exceptions import (
    ConfigurationError,
    ConflictError,
    NotFoundError,
    ResultSourceError,
    TooManyQuestionsError,
)
from ..security.limits import SlidingWindowLimiter
from ..storage import CampaignStore

#: How long an answer waits for the person who looks at it, and how many wait.
_HELD_S, _HELD = 15 * 60, 8
_HOUR_S = 60 * 60.0

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Asked:
    """What a question about visits needs."""

    first: date
    last: date
    #: The names of the campaign in links. Empty: the ones that the program knows.
    link_names: tuple[str, ...] = ()

    @property
    def days(self) -> tuple[date, date]:
        return self.first, self.last


@dataclass(frozen=True)
class SourcePreview:
    """What a service says, and what saving it would change. Nothing is saved yet."""

    #: Rows of earlier answers that would not count any more.
    replaced: int
    #: The import that says the same, if the page has its numbers and no newer ones.
    same: PerformanceImport | None
    #: Stands for exactly these numbers. Saving needs it.
    fingerprint: str


@dataclass(frozen=True)
class Quota:
    """How many requests may go to a service from here. Its own limit is for the whole account."""

    #: From one tenant within an hour.
    tenant: int
    #: From the whole server within ``server_s`` seconds.
    server: int
    server_s: float = _HOUR_S
    #: From one tenant within ``server_s`` seconds, on a server that it does not have alone.
    #: Without it, a tenant can use up a long window of all in a few hours.
    tenant_long: int | None = None


class Questions:
    """Counts the requests to one service, so that one tenant cannot use up the limit of all.
    A team is one tenant: its members share what it may ask.
    """

    def __init__(
        self,
        service: str,
        quota: Quota,
        *,
        alone: Callable[[], bool] = lambda: True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``alone``: whether one tenant has the server to itself, and so all that it may ask."""
        self._service = service
        self._alone = alone
        own = [SlidingWindowLimiter(quota.tenant, _HOUR_S, clock=clock)]
        if quota.tenant_long is not None:
            own.append(SlidingWindowLimiter(quota.tenant_long, quota.server_s, clock=clock))
        self._tenant = tuple(own)
        self._server = SlidingWindowLimiter(quota.server, quota.server_s, clock=clock)
        self._lock = threading.Lock()

    def need(self, scope: Scope, requests: int = 1) -> None:
        """Say before the first of several requests if they cannot all be made. Counts none.

        Raises:
            TooManyQuestionsError: with how long to wait for all of them.
        """
        tenant = _key(scope)
        own = self._tenant[:1] if self._alone() else self._tenant
        limits = [*((limiter, tenant) for limiter in own), (self._server, "")]
        waits = [limiter.blocked_for(key, requests) or 0 for limiter, key in limits]
        if wait := max(waits):
            # The longest wait says why. Of two that are as long, the tenant's own comes first.
            limiter, key = limits[waits.index(wait)]
            who = "your team" if scope.person else "you"
            if limiter is self._server:
                who = "this server"
            raise TooManyQuestionsError(
                f"{self._why(limiter, limiter.left(key), requests, who)} "
                f"Ask again in {duration(wait)}.",
                wait,
            )

    def count(self, scope: Scope) -> None:
        """Count a request right before it is made.

        Raises:
            TooManyQuestionsError: if it must not be made. It does not count then.
        """
        with self._lock:  # it counts for all of them or for none
            self.need(scope)
            for limiter in self._tenant:
                limiter.check(_key(scope))
            self._server.check("")

    def _why(self, limiter: SlidingWindowLimiter, left: int, requests: int, who: str) -> str:
        hours = round(limiter.window_s / _HOUR_S)
        within = "an hour" if hours == 1 else f"{hours} hours"
        all_ = " for all who use it" if limiter is self._server else ""
        if left:
            has = "have" if who == "you" else "has"
            return (
                f"This takes {requests} requests to {self._service}, and {who} {has} {left} left "
                f"within {within}{all_}."
            )
        return (
            f"{self._service} got {limiter.limit} requests from {who} within {within}, which is "
            f"the limit{all_}."
        )


class Answer(Protocol):
    """What a service said about one campaign."""

    @property
    def fingerprint(self) -> str:
        """Stands for exactly the numbers in it."""


_A = TypeVar("_A", bound=Answer)


class ResultSource(Protocol[_A]):
    @property
    def id(self) -> Source: ...

    @property
    def name(self) -> str: ...

    @property
    def counts(self) -> Literal["visits", "totals"]:
        """The visits of a website by the day, or the total of each post or email."""

    @property
    def quota(self) -> Quota: ...

    def check(self) -> None:
        """Raise ``ConfigurationError`` if the settings cannot be used. Asks nobody."""

    def ask(
        self, scope: Scope, campaign: Campaign, asked: Asked | None, questions: Questions
    ) -> _A:
        """Ask the service, and count every request that it takes.

        Raises:
            ConfigurationError: if the question or the settings cannot be used.
            TooManyQuestionsError: if the service got too many requests from here.
            ResultSourceError: with why there is no answer.
        """

    def preview(self, scope: Scope, campaign_id: str, answer: _A) -> SourcePreview: ...

    def save(self, scope: Scope, campaign_id: str, answer: _A) -> PerformanceImport:
        """
        Raises:
            ConfigurationError: if there is no number in the answer.
            ConflictError: if the same answer is here already.
        """


@dataclass(frozen=True)
class SourceState:
    id: Source
    name: str
    counts: Literal["visits", "totals"]
    #: Why it cannot be asked, although it is set up.
    problem: str | None


#: Who asked which service for which campaign, what they asked, and the fingerprint they saw.
_HeldKey = tuple[Scope, str, str, "Asked | None", str]


@dataclass
class _Held:
    """Answers that somebody is looking at, the oldest first."""

    clock: Callable[[], float]
    _answers: OrderedDict[_HeldKey, tuple[float, Answer]] = field(default_factory=OrderedDict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def keep(self, key: _HeldKey, answer: Answer) -> None:
        with self._lock:
            self._answers.pop(key, None)
            self._answers[key] = (self.clock() + _HELD_S, answer)
            while len(self._answers) > _HELD:
                self._answers.popitem(last=False)

    def take(self, key: _HeldKey) -> Answer | None:
        with self._lock:
            until, answer = self._answers.pop(key, (0.0, None))
        return answer if self.clock() < until else None


class ResultSources:
    def __init__(
        self,
        sources: Sequence[ResultSource[Any]],
        campaigns: CampaignStore,
        *,
        alone: Callable[[], bool] = lambda: True,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """``alone``: whether one tenant has the server to itself, see :class:`Questions`."""
        self._sources: dict[str, ResultSource[Any]] = {source.id: source for source in sources}
        #: Of each source.
        self._questions = {
            key: Questions(s.name, s.quota, alone=alone) for key, s in self._sources.items()
        }
        self._campaigns = campaigns
        self._held = _Held(clock)

    def states(self) -> tuple[SourceState, ...]:
        """The services that are set up. None of them is asked."""
        states = []
        for source in self._sources.values():
            problem = None
            try:
                source.check()
            except ConfigurationError as exc:
                problem = str(exc)
            states.append(SourceState(source.id, source.name, source.counts, problem))
        return tuple(states)

    def look(
        self, scope: Scope, campaign_id: str, source_id: str, asked: Asked | None = None
    ) -> SourcePreview:
        """Ask a service, and say what saving the answer would change.

        Raises:
            NotFoundError: if the campaign is not in the scope, or no such service is set up.
            ConfigurationError, TooManyQuestionsError, ResultSourceError: as in
                :meth:`ResultSource.ask`.
        """
        campaign = self._campaigns.get(scope, campaign_id)
        source = self._source(source_id)
        answer = self._ask(source, scope, campaign, asked)
        self._held.keep((scope, campaign_id, source_id, asked, answer.fingerprint), answer)
        return source.preview(scope, campaign_id, answer)

    def save(
        self,
        scope: Scope,
        campaign_id: str,
        source_id: str,
        asked: Asked | None,
        fingerprint: str,
    ) -> PerformanceImport:
        """Save the answer that a person saw.

        Raises:
            NotFoundError, ConfigurationError, TooManyQuestionsError, ResultSourceError: as
                :meth:`look`. A held answer needs no question.
            ConflictError: if the service says something else by now, or the same answer is here
                already.
        """
        campaign = self._campaigns.get(scope, campaign_id)
        source = self._source(source_id)
        answer = self._held.take((scope, campaign_id, source_id, asked, fingerprint))
        if answer is None:
            answer = self._ask(source, scope, campaign, asked)
        if answer.fingerprint != fingerprint:
            raise ConflictError(
                f"{source.name} has other numbers now than the ones you saw. Nothing was saved."
            )
        return source.save(scope, campaign_id, answer)

    def _source(self, source_id: str) -> ResultSource[Any]:
        if (source := self._sources.get(source_id)) is None:
            raise NotFoundError(f"No service {source_id!r} is set up for results on this server.")
        return source

    def _ask(
        self, source: ResultSource[Any], scope: Scope, campaign: Campaign, asked: Asked | None
    ) -> Answer:
        try:
            answer: Answer = source.ask(scope, campaign, asked, self._questions[source.id])
        except ResultSourceError as exc:
            logger.warning("%s gave no results: %s", source.name, exc.message)
            raise
        return answer


def _key(scope: Scope) -> str:
    return json.dumps([scope.org_id, scope.user_id])


def duration(seconds: float) -> str:
    """A time to wait, never shorter than it is."""
    count, unit = math.ceil(seconds / 60), "minute"
    if count > 90:
        count, unit = math.ceil(seconds / _HOUR_S), "hour"
    return f"{count} {unit}{'' if count == 1 else 's'}"
