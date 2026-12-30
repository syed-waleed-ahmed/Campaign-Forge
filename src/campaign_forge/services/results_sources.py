"""Results that a service is asked for instead of a file: look first, then save (ADR-074).

Nothing asks by itself. A person chooses the days, sees what would come in and what is left
out, and accepts it. What is saved is what was shown: an answer is held for a while, and if it
is not held any more, the service is asked again and has to say the same.

A service is a :class:`ResultSource`. What all of them share is here.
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
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Protocol

from ..domain.campaign import Campaign
from ..domain.performance import Limit, PerformanceImport, SiteRow, Source
from ..domain.scope import Scope
from ..exceptions import (
    ConfigurationError,
    ConflictError,
    NotFoundError,
    ResultSourceError,
    TooManyQuestionsError,
)
from ..security.limits import SlidingWindowLimiter
from ..storage import CampaignStore, PerformanceStore
from ..storage.performance import visits_digest
from .links import link_name, typed_link_name
from .results import CampaignMetrics, ResultsService, TextResult

#: The most days in one question: two years, one of them a leap year.
MAX_DAYS = 731
#: How long an answer waits for the person who looks at it, and how many wait.
_HELD_S, _HELD = 15 * 60, 8
#: How often one tenant and the whole server may ask a service in an hour. Its quota is for all
#: of them together: Google takes 120 requests an hour whose answer can fall under thresholds.
_PER_TENANT, _PER_SERVER, _HOUR_S = 30, 100, 60 * 60

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Asked:
    first: date
    last: date
    #: The names of the campaign in links. Empty: the ones that the program knows.
    link_names: tuple[str, ...] = ()
    #: Whether the person may hear which other campaigns the service has visits for.
    others: bool = False

    @property
    def days(self) -> tuple[date, date]:
        return self.first, self.last


Reason = Literal["unknown_text", "no_text", "other_campaign"]


@dataclass(frozen=True)
class LeftOut:
    """Visits that belong to no text of the campaign.

    * ``unknown_text``: the link names a text that the campaign does not have.
    * ``no_text``: the link names the campaign and no text.
    * ``other_campaign``: the link looks like one of this program and names another campaign.
    """

    reason: Reason
    visits: int
    #: What the links name instead, the one with the most visits first.
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Found:
    """What a service has about one campaign."""

    rows: tuple[SiteRow, ...]
    left_out: tuple[LeftOut, ...]
    limits: tuple[Limit, ...]
    #: The names of the campaign in links that were looked for.
    link_names: tuple[str, ...]
    #: Where a day begins at the service.
    time_zone: str


class ResultSource(Protocol):
    @property
    def id(self) -> Source: ...

    @property
    def name(self) -> str: ...

    def check(self) -> None:
        """Raise ``ConfigurationError`` if the settings cannot be used. Asks nobody."""

    def find(self, scope: Scope, campaign: Campaign, asked: Asked) -> Found:
        """Ask the service. ``asked.link_names`` has at least one name.

        Raises:
            ConfigurationError: if the settings cannot be used.
            ResultSourceError: with why there is no answer.
        """


@dataclass(frozen=True)
class SourceState:
    id: Source
    name: str
    #: Why it cannot be asked, although it is set up.
    problem: str | None


@dataclass(frozen=True)
class SourcePreview:
    """What a service says, and what saving it would change. Nothing is saved yet."""

    asked: Asked
    found: Found
    channels: tuple[CampaignMetrics, ...]
    total: CampaignMetrics | None
    texts: tuple[TextResult, ...]
    #: Rows of earlier answers that would not count any more.
    replaced: int
    #: The import that has the same answer, if no newer one is about its days.
    same: PerformanceImport | None
    #: Other campaigns whose links have the same name. Nobody can tell the visits apart.
    namesakes: tuple[str, ...]
    #: If this server can have other tenants. The service has the links of all of them, so the
    #: same can happen with a campaign that this tenant does not know.
    shared: bool
    #: Stands for exactly these numbers. Saving needs it.
    fingerprint: str


@dataclass
class _Held:
    """Answers that somebody is looking at, the oldest first."""

    clock: Callable[[], float]
    _answers: OrderedDict[tuple[Scope, str, str], tuple[float, Found]] = field(
        default_factory=OrderedDict
    )
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def keep(self, key: tuple[Scope, str, str], found: Found) -> None:
        with self._lock:
            self._answers.pop(key, None)
            self._answers[key] = (self.clock() + _HELD_S, found)
            while len(self._answers) > _HELD:
                self._answers.popitem(last=False)

    def take(self, key: tuple[Scope, str, str]) -> Found | None:
        with self._lock:
            until, found = self._answers.pop(key, (0.0, None))
        return found if self.clock() < until else None


class Questions:
    """Counts how often a service is asked, so that one tenant cannot use up the quota of all."""

    def __init__(
        self,
        *,
        tenant: int = _PER_TENANT,
        server: int = _PER_SERVER,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._tenant = SlidingWindowLimiter(tenant, _HOUR_S, clock=clock)
        self._server = SlidingWindowLimiter(server, _HOUR_S, clock=clock)
        self._lock = threading.Lock()

    def count(self, scope: Scope, source: ResultSource) -> None:
        """Count a question right before it is asked. The members of a team count as one.

        Raises:
            TooManyQuestionsError: if it must not be asked. It does not count then.
        """
        tenant = json.dumps([source.id, scope.org_id, scope.user_id])
        with self._lock:  # it counts for both or for none
            own = self._tenant.blocked_for(tenant) or 0
            everybody = self._server.blocked_for(source.id) or 0
            if not own and not everybody:
                self._tenant.check(tenant)
                self._server.check(source.id)
                return
        if own >= everybody:
            who = "Your team has" if scope.person else "You have"
            limit, whose = self._tenant.limit, "the limit"
        else:
            who, limit = "This server has", self._server.limit
            whose = "the limit for all who use it"
        wait = max(own, everybody)
        minutes = math.ceil(wait / 60)
        raise TooManyQuestionsError(
            f"{who} asked {source.name} {limit} times within an hour, which is {whose}. "
            f"Ask again in {minutes} minute{'' if minutes == 1 else 's'}.",
            wait,
        )


class ResultSources:
    def __init__(
        self,
        sources: Sequence[ResultSource],
        store: PerformanceStore,
        campaigns: CampaignStore,
        results: ResultsService,
        *,
        shared: bool,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """``shared``: if others than the user of this computer, and the team of that user, can
        use the server."""
        self._sources: dict[str, ResultSource] = {source.id: source for source in sources}
        self._store = store
        self._campaigns = campaigns
        self._results = results
        self._shared = shared
        self._clock = clock
        self._held = _Held(clock)
        self._questions = Questions()

    def states(self) -> tuple[SourceState, ...]:
        """The services that are set up. None of them is asked."""
        states = []
        for source in self._sources.values():
            problem = None
            try:
                source.check()
            except ConfigurationError as exc:
                problem = str(exc)
            states.append(SourceState(source.id, source.name, problem))
        return tuple(states)

    def look(self, scope: Scope, campaign_id: str, source_id: str, asked: Asked) -> SourcePreview:
        """Ask a service, and say what saving the answer would change.

        Raises:
            NotFoundError: if the campaign is not in the scope, or no such service is set up.
            ConfigurationError: if the days, the names or the settings cannot be used.
            TooManyQuestionsError: if the service was asked too often within an hour.
            ResultSourceError: with why there is no answer.
        """
        campaign = self._campaigns.get(scope, campaign_id)
        source = self._source(source_id)
        found = self._find(scope, campaign, source, asked)
        fingerprint = visits_digest(source.id, asked.days, found.rows)
        self._held.keep((scope, campaign_id, fingerprint), found)
        channels, total = self._results.of_visits(found.rows)
        return SourcePreview(
            asked=asked,
            found=found,
            channels=channels,
            total=total,
            texts=self._results.texts_of_visits(scope, campaign_id, found.rows),
            replaced=self._store.replaced_visits(scope, campaign_id, asked.days),
            same=self._same(scope, campaign_id, fingerprint, found),
            namesakes=self._namesakes(scope, campaign_id, found.link_names),
            shared=self._shared,
            fingerprint=fingerprint,
        )

    def save(
        self, scope: Scope, campaign_id: str, source_id: str, asked: Asked, fingerprint: str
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
        found = self._held.take((scope, campaign_id, fingerprint))
        if found is None:
            found = self._find(scope, campaign, source, asked)
        if visits_digest(source.id, asked.days, found.rows) != fingerprint:
            raise ConflictError(
                f"{source.name} has other numbers now than the ones you saw. Nothing was saved."
            )
        if not found.rows:
            raise ConfigurationError("There is no visit in this answer, so nothing was saved.")
        return self._store.add_visits(
            scope,
            campaign_id,
            source=source.id,
            name=source.name,
            rows=found.rows,
            days=asked.days,
            limits=found.limits,
            link_names=found.link_names,
        )

    def _same(
        self, scope: Scope, campaign_id: str, fingerprint: str, found: Found
    ) -> PerformanceImport | None:
        if not found.rows:
            return None
        return self._store.same_visits(
            scope,
            campaign_id,
            fingerprint,
            limits=found.limits,
            link_names=found.link_names,
        )

    def _source(self, source_id: str) -> ResultSource:
        if (source := self._sources.get(source_id)) is None:
            raise NotFoundError(f"No service {source_id!r} is set up for results on this server.")
        return source

    def _find(self, scope: Scope, campaign: Campaign, source: ResultSource, asked: Asked) -> Found:
        self._check_days(asked)
        try:
            typed = [typed_link_name(name) for name in asked.link_names]
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None
        # The campaign can have had another name when its links were made. What was asked for
        # last time is asked for again, or its visits would be gone without a word.
        names = typed or (
            link_name(campaign.name),
            *self._names_before(scope, campaign.id, source.id),
        )
        asked = Asked(
            asked.first, asked.last, tuple(dict.fromkeys(names)), self._hears_of_others(scope)
        )
        source.check()  # with settings that cannot be used, nobody is asked
        self._questions.count(scope, source)
        try:
            return source.find(scope, campaign, asked)
        except ResultSourceError as exc:
            logger.warning("%s gave no results: %s", source.name, exc.message)
            raise

    def _hears_of_others(self, scope: Scope) -> bool:
        """What a service has is of the whole server, so another name in it can be a campaign of
        somebody else. The user of this computer may hear of it, and the team of that user if
        nobody else is here."""
        return scope == Scope.local() and (scope.person is None or not self._shared)

    def _check_days(self, asked: Asked) -> None:
        if asked.first > asked.last:
            raise ConfigurationError("The first day is after the last one.")
        if (asked.last - asked.first).days >= MAX_DAYS:
            raise ConfigurationError("Ask for two years at most.")
        # In the first time zone it is tomorrow for some hours already.
        today = datetime.fromtimestamp(self._clock(), timezone(timedelta(hours=14))).date()
        if asked.last > today:
            raise ConfigurationError("The last day is in the future.")

    def _names_before(self, scope: Scope, campaign_id: str, source_id: str) -> tuple[str, ...]:
        imports = self._store.imports(scope, campaign_id)
        return next((entry.link_names for entry in imports if entry.source == source_id), ())

    def _namesakes(
        self, scope: Scope, campaign_id: str, link_names: Sequence[str]
    ) -> tuple[str, ...]:
        """The other campaigns that have, or once had, links with one of these names."""
        before = self._store.link_names(scope)
        return tuple(
            name
            for other, name in self._campaigns.names(scope).items()
            if other != campaign_id
            and not {link_name(name), *before.get(other, ())}.isdisjoint(link_names)
        )
