"""Google Analytics as a source of results: whose visits the tagged links brought (ADR-074)."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from ..config import Settings
from ..domain.campaign import Campaign
from ..domain.performance import Limit, PerformanceImport, SiteRow, Source
from ..domain.scope import Scope
from ..exceptions import ConfigurationError
from ..storage import CampaignStore, PerformanceStore
from ..storage.performance import visits_digest
from ..tools.google_analytics import GoogleAnalytics, LinkVisits
from .links import link_name, typed_link_name
from .parts import TAG_PATTERN
from .results import MAX_NAMED_TAGS, CampaignMetrics, ResultsService, TextResult
from .results_sources import Asked, Questions, Quota, SourcePreview

#: The most days in one question: two years, one of them a leap year.
MAX_DAYS = 731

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
    """What Google Analytics has about one campaign."""

    #: The days and the names in links that were asked for.
    asked: Asked
    rows: tuple[SiteRow, ...]
    left_out: tuple[LeftOut, ...]
    limits: tuple[Limit, ...]
    #: Where a day begins at the service.
    time_zone: str

    @property
    def fingerprint(self) -> str:
        return visits_digest(GoogleAnalyticsSource.id, self.asked.days, self.rows)


@dataclass(frozen=True)
class VisitsPreview(SourcePreview):
    found: Found
    channels: tuple[CampaignMetrics, ...]
    total: CampaignMetrics | None
    texts: tuple[TextResult, ...]
    #: Other campaigns whose links have the same name. Nobody can tell the visits apart.
    namesakes: tuple[str, ...]
    #: If this server can have other tenants. The service has the links of all of them, so the
    #: same can happen with a campaign that this tenant does not know.
    shared: bool


class GoogleAnalyticsSource:
    id: Source = "ga4"
    name = "Google Analytics"
    counts: Literal["visits", "totals"] = "visits"
    #: Google takes 120 requests an hour whose answer can fall under thresholds.
    quota = Quota(tenant=30, server=100)

    def __init__(
        self,
        client: GoogleAnalytics | None,
        store: PerformanceStore,
        campaigns: CampaignStore,
        results: ResultsService,
        *,
        shared: Callable[[], bool],
        problem: str = "",
        clock: Callable[[], float] = time.time,
    ) -> None:
        """``shared``: whether others than the user of this computer, and the team of that user,
        can use the server."""
        self._client = client
        self._store = store
        self._campaigns = campaigns
        self._results = results
        self._shared = shared
        self._problem = problem
        self._clock = clock

    @classmethod
    def configured(
        cls,
        settings: Settings,
        store: PerformanceStore,
        campaigns: CampaignStore,
        results: ResultsService,
        client: GoogleAnalytics | None = None,
        *,
        shared: Callable[[], bool],
    ) -> GoogleAnalyticsSource | None:
        """The source, or ``None`` if neither of its settings is there. Tests give a client."""
        problem = ""
        if client is None:
            if not settings.ga4_property_id.strip() and not settings.ga4_key_file.strip():
                return None
            try:
                client = GoogleAnalytics.configured(settings.ga4_property_id, settings.ga4_key_file)
            except ConfigurationError as exc:
                problem = str(exc)
        return cls(client, store, campaigns, results, shared=shared, problem=problem)

    def _ready(self) -> GoogleAnalytics:
        if self._client is None:
            raise ConfigurationError(self._problem)
        return self._client

    def check(self) -> None:
        self._ready().check()

    # ------------------------------------------------------------------ #
    # Ask
    # ------------------------------------------------------------------ #
    def ask(
        self, scope: Scope, campaign: Campaign, asked: Asked | None, questions: Questions
    ) -> Found:
        if asked is None:
            raise ConfigurationError(f"Say for which days to ask {self.name}.")
        self._check_days(asked)
        try:
            typed = [typed_link_name(name) for name in asked.link_names]
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None
        # The campaign can have had another name when its links were made. What was asked for
        # last time is asked for again, or its visits would be gone without a word.
        names = typed or (link_name(campaign.name), *self._names_before(scope, campaign.id))
        self.check()  # with settings that cannot be used, nobody is asked
        questions.count(scope)
        return self._find(scope, campaign, Asked(*asked.days, tuple(dict.fromkeys(names))))

    def _check_days(self, asked: Asked) -> None:
        if asked.first > asked.last:
            raise ConfigurationError("The first day is after the last one.")
        if (asked.last - asked.first).days >= MAX_DAYS:
            raise ConfigurationError("Ask for two years at most.")
        # In the first time zone it is tomorrow for some hours already.
        today = datetime.fromtimestamp(self._clock(), timezone(timedelta(hours=14))).date()
        if asked.last > today:
            raise ConfigurationError("The last day is in the future.")

    def _names_before(self, scope: Scope, campaign_id: str) -> tuple[str, ...]:
        imports = self._store.imports(scope, campaign_id)
        return next((entry.link_names for entry in imports if entry.source == self.id), ())

    def _find(self, scope: Scope, campaign: Campaign, asked: Asked) -> Found:
        others = TAG_PATTERN if self._hears_of_others(scope) else None
        report = self._ready().visits(asked.first, asked.last, asked.link_names, content=others)
        own = {name.casefold() for name in asked.link_names}
        here = [row for row in report.rows if row.campaign.casefold() in own]
        elsewhere = [row for row in report.rows if row.campaign.casefold() not in own]
        texts = self._results.texts_named(scope, campaign.id, {_tag(row) for row in here})
        visits: dict[tuple[date, str], tuple[int, float]] = {}
        for row in here:  # the same link can be there twice, written in two ways
            if (tag := _tag(row)) in texts:
                before = visits.get((row.day, tag), (0, 0.0))
                visits[row.day, tag] = (before[0] + row.visits, before[1] + row.key_events)
        left_out = (
            _left_out("unknown_text", (r for r in here if _tag(r) and _tag(r) not in texts)),
            _left_out("no_text", (r for r in here if not _tag(r))),
            _left_out("other_campaign", elsewhere),
        )
        return Found(
            asked=asked,
            rows=tuple(
                SiteRow(
                    day=day,
                    channel=texts[tag].part.channel,
                    tag=tag,
                    visits=count,
                    key_events=events,
                )
                for (day, tag), (count, events) in sorted(visits.items())
                if count or events
            ),
            left_out=tuple(group for group in left_out if group is not None),
            limits=report.limits,
            time_zone=report.time_zone,
        )

    def _hears_of_others(self, scope: Scope) -> bool:
        """The property is of the whole server, so another name in it can be a campaign of
        somebody else. The user of this computer may hear of it, and the team of that user if
        nobody else is here."""
        return scope == Scope.local() and (scope.person is None or not self._shared())

    # ------------------------------------------------------------------ #
    # Look and save
    # ------------------------------------------------------------------ #
    def preview(self, scope: Scope, campaign_id: str, answer: Found) -> VisitsPreview:
        channels, total = self._results.of_visits(answer.rows)
        names = answer.asked.link_names
        return VisitsPreview(
            replaced=self._store.replaced_visits(scope, campaign_id, answer.asked.days),
            same=self._same(scope, campaign_id, answer),
            fingerprint=answer.fingerprint,
            found=answer,
            channels=channels,
            total=total,
            texts=self._results.texts_of_visits(scope, campaign_id, answer.rows),
            namesakes=self._namesakes(scope, campaign_id, names),
            shared=self._shared(),
        )

    def save(self, scope: Scope, campaign_id: str, answer: Found) -> PerformanceImport:
        if not answer.rows:
            raise ConfigurationError("There is no visit in this answer, so nothing was saved.")
        return self._store.add_visits(
            scope,
            campaign_id,
            source=self.id,
            name=self.name,
            rows=answer.rows,
            days=answer.asked.days,
            limits=answer.limits,
            link_names=answer.asked.link_names,
        )

    def _same(self, scope: Scope, campaign_id: str, answer: Found) -> PerformanceImport | None:
        if not answer.rows:
            return None
        return self._store.same_visits(
            scope,
            campaign_id,
            answer.fingerprint,
            limits=answer.limits,
            link_names=answer.asked.link_names,
        )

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


def _tag(row: LinkVisits) -> str:
    return row.content.strip().casefold()


def _left_out(reason: Reason, rows: Iterable[LinkVisits]) -> LeftOut | None:
    names: Counter[str] = Counter()
    for row in rows:
        names[row.campaign if reason == "other_campaign" else _tag(row)] += row.visits
    if not names.total():
        return None
    named = [name for name, _ in names.most_common() if name]
    return LeftOut(reason, names.total(), tuple(named[:MAX_NAMED_TAGS]))
