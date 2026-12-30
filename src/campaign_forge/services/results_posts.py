"""Buffer and Brevo as sources of results: the totals of what was sent to them (ADR-075).

Each post or email that is out gives one row, on the day it went out, with what was counted
since then. Only what this campaign sent from here is asked for, by the ids that the services
gave at that time.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from ..agents.schemas import ChannelMetrics, add_up, metrics_of
from ..domain.campaign import Campaign
from ..domain.delivery import Delivery
from ..domain.performance import (
    METRICS,
    Counts,
    Metric,
    PerformanceImport,
    PerformanceRow,
    ServiceRow,
    Source,
)
from ..domain.scope import Scope
from ..exceptions import ConfigurationError, ServiceError
from ..storage import CampaignStore, DeliveryStore, PerformanceStore
from ..storage.performance import totals_digest
from ..tools.buffer import BufferChannel
from .connectors import Clients
from .parts import Tag
from .post_numbers import Asking, NoNumbers, Numbers, PostReader, Reason, no_answer
from .results import KnownText, ResultsService
from .results_brevo import BrevoEmails
from .results_buffer import BufferPosts
from .results_overlaps import Overlap, find_overlaps
from .results_sources import Asked, Questions, Quota, SourcePreview

#: For any other reason, a post or an email never had a number.
_HAD_NUMBERS: frozenset[Reason] = frozenset(
    {"no_date", "no_numbers", "gone", "hidden", "account_gone"}
)
#: What a total of the channels can have. Visits come from somewhere else.
_REPORTED: tuple[Metric, ...] = tuple(m for m in METRICS if m in ChannelMetrics.model_fields)

#: A text in a channel. All posts of it there share this place in the results.
Place = tuple[str, str]


@dataclass(frozen=True)
class SentPart:
    """A post in Buffer or an email in Brevo that was sent there from here."""

    tag: str
    text: KnownText
    #: The account in Buffer or the sender in Brevo, as it was called when it was sent.
    account: str
    #: What the service says about it now.
    said: Numbers | NoNumbers

    @property
    def place(self) -> Place:
        return self.tag, self.said.channel.casefold()


@dataclass(frozen=True)
class Totals:
    """What a service says about the posts or emails of one campaign."""

    source: Source
    #: The newest first.
    parts: tuple[SentPart, ...]
    #: How many older ones it was not asked about.
    more: int

    @property
    def counted(self) -> list[tuple[SentPart, Numbers]]:
        return [(part, part.said) for part in self.parts if isinstance(part.said, Numbers)]

    @property
    def left_out(self) -> list[tuple[SentPart, NoNumbers]]:
        return [(part, part.said) for part in self.parts if isinstance(part.said, NoNumbers)]

    @property
    def rows(self) -> list[PerformanceRow]:
        return [
            PerformanceRow(
                day=said.day,
                channel=said.channel,
                tag=part.tag,
                impressions=said.impressions,
                clicks=said.clicks,
            )
            for part, said in self.counted
        ]

    @property
    def fingerprint(self) -> str:
        return totals_digest(self.source, self.rows)


@dataclass(frozen=True)
class Dropped:
    """A saved number that would not count any more, although its post has no newer one."""

    tag: str
    text: KnownText
    channel: str
    day: date


@dataclass(frozen=True)
class TotalsPreview(SourcePreview):
    found: Totals
    #: Numbers that would go because another post of the same text in the same channel takes the
    #: place of all of them.
    dropped: tuple[Dropped, ...]
    #: Where a file has numbers that can be about the same posts. Both would count.
    overlaps: tuple[Overlap, ...]
    #: The channels of files with impressions or clicks. The same posts can be there under a
    #: name that nobody recognises.
    file_channels: tuple[str, ...]
    #: Totals of the campaign that would not be complete any more, because the service does not
    #: report these numbers.
    incomplete: tuple[Metric, ...]
    #: Where a number is saved, and this answer has no other one.
    staying: frozenset[Place] = field(repr=False)

    def stays(self, part: SentPart) -> bool:
        """Whether a post without a number had one before, which stays."""
        said = part.said
        had = isinstance(said, NoNumbers) and said.reason in _HAD_NUMBERS
        return had and part.place in self.staying


class PostTotals:
    """What one service that posts or emails are sent to says about them."""

    counts: Literal["visits", "totals"] = "totals"

    def __init__(
        self,
        reader: PostReader,
        problem: str,
        deliveries: DeliveryStore,
        store: PerformanceStore,
        campaigns: CampaignStore,
        results: ResultsService,
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        """``problem``: why it cannot be asked, although it has a key."""
        self._reader = reader
        self._problem = problem
        self._deliveries = deliveries
        self._store = store
        self._campaigns = campaigns
        self._results = results
        self._clock = clock
        self._sleep = sleep

    @property
    def id(self) -> Source:
        return self._reader.id

    @property
    def name(self) -> str:
        return self._reader.name

    @property
    def quota(self) -> Quota:
        return self._reader.quota

    def check(self) -> None:
        if self._problem:
            raise ConfigurationError(self._problem)

    # ------------------------------------------------------------------ #
    # Ask
    # ------------------------------------------------------------------ #
    def ask(
        self, scope: Scope, campaign: Campaign, asked: Asked | None, questions: Questions
    ) -> Totals:
        if asked is not None:
            raise ConfigurationError(
                f"{self.name} gives the total of each post or email since it went out, so ask "
                "it without days and names."
            )
        self.check()
        made = self._deliveries.made(scope, campaign.id, self._reader.destination)
        newest = made[: self._reader.most]
        if wanted := self._reader.requests(newest):
            questions.need(scope, wanted)
        asking = Asking(
            self.name, lambda: questions.count(scope), clock=self._clock, sleep=self._sleep
        )
        try:
            said = self._reader.read(newest, asking)
        except ServiceError as exc:
            raise no_answer(exc) from None
        parts = self._parts(scope, campaign.id, newest, said)
        return Totals(self.id, parts, more=len(made) - len(newest))

    def _parts(
        self,
        scope: Scope,
        campaign_id: str,
        sent: Sequence[Delivery],
        said: Sequence[Numbers | NoNumbers],
    ) -> tuple[SentPart, ...]:
        names = {item.id: item.name for item, _ in self._campaigns.items(scope, campaign_id)}
        tags = [str(Tag(names[d.item_id], d.part or 1, d.version)) for d in sent]
        texts = self._results.texts_named(scope, campaign_id, set(tags))
        return tuple(
            SentPart(tag, texts[tag], delivery.target_name, one)
            for delivery, tag, one in zip(sent, tags, said, strict=True)
        )

    # ------------------------------------------------------------------ #
    # Look and save
    # ------------------------------------------------------------------ #
    def preview(self, scope: Scope, campaign_id: str, answer: Totals) -> TotalsPreview:
        rows = answer.rows
        new = [
            ServiceRow(
                source=self.id,
                service=self.name,
                day=row.day,
                channel=row.channel,
                tag=row.tag,
                impressions=row.impressions,
                clicks=row.clicks,
            )
            for row in rows
        ]
        places = {_place(row) for row in new}
        saved = self._store.service_rows(scope, campaign_id)
        own = [row for row in saved if row.source == self.id]
        going = [row for row in own if _place(row) in places]
        staying = [row for row in own if _place(row) not in places]
        others = [row for row in saved if row.source != self.id]
        files = self._store.file_sums(scope, campaign_id)
        named = {
            part.name.casefold(): part.name
            for part in files
            if part.known.impressions or part.known.clicks
        }
        same = self._store.same_totals(scope, campaign_id, answer.fingerprint) if rows else None
        return TotalsPreview(
            replaced=len(going),
            same=same,
            fingerprint=answer.fingerprint,
            found=answer,
            dropped=self._dropped(scope, campaign_id, going, new),
            overlaps=find_overlaps(
                ((part.name, part.tag, part.known) for part in files), [*staying, *new]
            ),
            file_channels=tuple(named.values()),
            incomplete=_incomplete([*files, *saved], [*files, *others, *staying, *new]),
            staying=frozenset(_place(row) for row in staying),
        )

    def save(self, scope: Scope, campaign_id: str, answer: Totals) -> PerformanceImport:
        if not (rows := answer.rows):
            raise ConfigurationError("There is no number in this answer, so nothing was saved.")
        return self._store.add_totals(scope, campaign_id, source=self.id, name=self.name, rows=rows)

    def _dropped(
        self,
        scope: Scope,
        campaign_id: str,
        going: Sequence[ServiceRow],
        new: Sequence[ServiceRow],
    ) -> tuple[Dropped, ...]:
        """The day a post went out does not change. So a saved number of a day that no newer one
        of the same text and channel has is of a post that is not in this answer."""
        lost = Counter((*_place(row), row.day) for row in going)
        lost -= Counter((*_place(row), row.day) for row in new)
        texts = self._results.texts_named(scope, campaign_id, {tag for tag, _, _ in lost})
        names = {_place(row): row.channel for row in going}
        return tuple(
            Dropped(tag, texts[tag], names[tag, channel], day)
            for tag, channel, day in sorted(lost.elements())
        )


def sent_sources(
    clients: Clients,
    channels: Callable[[Callable[[], None]], Sequence[BufferChannel]],
    deliveries: DeliveryStore,
    store: PerformanceStore,
    campaigns: CampaignStore,
    results: ResultsService,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[PostTotals]:
    """Buffer and Brevo, each only if it has a key. For ``channels`` see :class:`BufferPosts`."""
    problems = dict(clients.problems)
    readers: tuple[tuple[object, PostReader], ...] = (
        (clients.buffer, BufferPosts(clients.buffer, channels, clock=clock)),
        (clients.brevo, BrevoEmails(clients.brevo)),
    )
    return [
        PostTotals(
            reader,
            problems.get(reader.destination, ""),
            deliveries,
            store,
            campaigns,
            results,
            clock=clock,
            sleep=sleep,
        )
        for client, reader in readers
        if client is not None or reader.destination in problems
    ]


def _place(row: PerformanceRow) -> Place:
    return row.tag.casefold(), row.channel.casefold()


def _incomplete(before: Sequence[Counts], after: Sequence[Counts]) -> tuple[Metric, ...]:
    """What the campaign has a total of, and would not have any more."""
    if not before:
        return ()
    was, would_be = (metrics_of("", add_up(rows)) for rows in (before, after))
    return tuple(
        metric
        for metric in _REPORTED
        if getattr(was, metric) is not None and getattr(would_be, metric) is None
    )
