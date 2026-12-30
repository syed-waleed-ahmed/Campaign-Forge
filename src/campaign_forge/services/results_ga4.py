"""Google Analytics as a source of results: whose visits the tagged links brought (ADR-074)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date

from ..config import Settings
from ..domain.campaign import Campaign
from ..domain.performance import SiteRow, Source
from ..domain.scope import Scope
from ..exceptions import ConfigurationError
from ..tools.google_analytics import GoogleAnalytics, LinkVisits
from .parts import TAG_PATTERN
from .results import MAX_NAMED_TAGS, ResultsService
from .results_sources import Asked, Found, LeftOut, Reason


class GoogleAnalyticsSource:
    id: Source = "ga4"
    name = "Google Analytics"

    def __init__(
        self, client: GoogleAnalytics | None, results: ResultsService, problem: str = ""
    ) -> None:
        self._client = client
        self._results = results
        self._problem = problem

    @classmethod
    def configured(
        cls, settings: Settings, results: ResultsService
    ) -> GoogleAnalyticsSource | None:
        """The source, or ``None`` if neither of its settings is there."""
        if not settings.ga4_property_id.strip() and not settings.ga4_key_file.strip():
            return None
        try:
            client = GoogleAnalytics.configured(settings.ga4_property_id, settings.ga4_key_file)
        except ConfigurationError as exc:
            return cls(None, results, str(exc))
        return cls(client, results)

    def _ready(self) -> GoogleAnalytics:
        if self._client is None:
            raise ConfigurationError(self._problem)
        return self._client

    def check(self) -> None:
        self._ready().check()

    def find(self, scope: Scope, campaign: Campaign, asked: Asked) -> Found:
        # The property is of the whole server. Only the user of this computer hears of other
        # names in it: for anybody else they can be the campaigns of another person.
        others = TAG_PATTERN if scope == Scope.local() else None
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
            link_names=asked.link_names,
            time_zone=report.time_zone,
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
