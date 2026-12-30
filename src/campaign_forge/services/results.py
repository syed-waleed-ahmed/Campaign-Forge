"""Results of a campaign: only what the user imported, and what code computes from it (ADR-056).

What web analytics counted on the website (ADR-074) stands beside what the channels report
about themselves. The two are never added up: they count the same people. The totals of posts and
emails (ADR-075) are what the channels report, so they are added to the numbers of files, and a
notice says where both can be about the same posts (:mod:`.results_overlaps`).

Nothing here is estimated, a benchmark or a forecast, and no model reads a file. If a service
says that its own number is an estimate, that is told beside it (:class:`SourceLimits`). Only the
assistant is told the sums and the names of the channels, as data of a stranger (ADR-062).
What was not measured is ``None``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, NamedTuple, get_args

from ..agents.schemas import (
    ChannelMetrics,
    PerformanceTable,
    SkippedRow,
    add_up,
    metrics_of,
    read_dated_performance,
    sample_size,
    totals,
    two_sided_p,
)
from ..agents.schemas.analytics import ALPHA
from ..domain.campaign import ContentItem
from ..domain.performance import (
    COSTS,
    MEASURES,
    METRICS,
    SITE_MEASURES,
    TOTAL_SOURCES,
    VISIT_SOURCES,
    Counts,
    Limit,
    Measurement,
    Metric,
    PerformanceImport,
    PerformanceRow,
    SiteRow,
    SiteSum,
    Source,
    Summed,
)
from ..domain.scope import Scope
from ..domain.tables import TooManyRowsError, UnclearDatesError
from ..exceptions import (
    ConfigurationError,
    NotFoundError,
    UnclearDatesFileError,
    UnreadableFileError,
)
from ..loaders import decode_text
from ..storage import CampaignStore, PerformanceStore
from ..storage.performance import MAX_ROWS_PER_IMPORT
from .links import landing_address
from .parts import Part, parts_of, read_tag
from .results_overlaps import Overlap, find_overlaps

#: Clicks out of impressions, conversions out of clicks, or key events out of visits.
Rate = Literal["click", "conversion", "key_event"]
RATES: tuple[Rate, ...] = get_args(Rate)
#: Differences to plan a test for, relative to the measured rate.
LIFTS = (0.1, 0.2, 0.3, 0.5)
#: How many unknown tags are named. The rest is counted.
MAX_NAMED_TAGS = 10
#: Limits that say that something is missing, so the real number can be higher. A sample can be
#: wrong in both directions: all of its numbers are an estimate, also a 0.
_INCOMPLETE = frozenset({"withheld", "other_row", "cut", "unfinished"})
_MESSAGE_CHARS = 300


class CampaignMetrics(ChannelMetrics):
    """What a channel reports about itself, and beside it what it brought to the website."""

    visits: int | None = None
    key_events: int | float | None = None
    #: Not a rate: one visit can have several key events.
    key_events_per_visit: float | None = None


@dataclass(frozen=True)
class Preview:
    """What a file says, and what saving it would change. Nothing is saved yet."""

    columns: Mapping[str, str]
    #: Measures that the file does not have.
    missing: tuple[str, ...]
    unused: tuple[str, ...]
    rows: int
    first_day: date | None
    last_day: date | None
    channels: tuple[ChannelMetrics, ...]
    total: ChannelMetrics | None
    skipped: tuple[SkippedRow, ...]
    #: Rows of earlier files that would not count any more.
    replaced: int
    #: The import that has the same rows, if all of them count.
    same: PerformanceImport | None
    #: Where a service has numbers that can be about the same posts. Both would count.
    overlaps: tuple[Overlap, ...]
    #: Rows that name a text of this campaign.
    matched: int
    #: What the other rows with something in this column name.
    unknown_tags: tuple[str, ...]


class KnownText(NamedTuple):
    """The text that a tag names."""

    item: ContentItem
    version: int
    part: Part


@dataclass(frozen=True)
class TextResult:
    """What one ad, post or email in one version did."""

    tag: str
    item: ContentItem
    version: int
    part: Part
    metrics: CampaignMetrics


@dataclass(frozen=True)
class DayResult:
    metrics: CampaignMetrics
    #: How many channels report something about themselves for this day.
    channels: int


@dataclass(frozen=True)
class TargetResult:
    metric: Metric
    target: float
    measured: float | None
    state: Literal["met", "not_met", "no_data"]
    #: Only for a count or an amount that is not complete: what is there of it. It is never
    #: the total, but the total cannot be lower. That can be enough for a state.
    known: float | None
    #: The channels of the rows without the number. None if it is a service that did not count
    #: everything.
    missing: tuple[str, ...]

    @property
    def at_most(self) -> bool:
        """Whether the target is a ceiling and not a goal to reach."""
        return self.metric in COSTS


@dataclass(frozen=True)
class SampleSize:
    """Impressions or clicks that each of two variants needs to show a difference."""

    lift: float
    #: ``None`` when the rate cannot grow by that much.
    per_variant: int | None


@dataclass(frozen=True)
class TestPlan:
    """How large a test has to be, from a rate that was measured."""

    #: The channel, or "Total".
    name: str
    rate: Rate
    hits: float
    base: int
    sizes: tuple[SampleSize, ...]


@dataclass(frozen=True)
class SourceLimits:
    """What limits the trust in the numbers of one service that count now."""

    source: Source
    name: str
    #: One of each kind, the one that limits more.
    limits: tuple[Limit, ...]


@dataclass(frozen=True)
class Results:
    imports: tuple[PerformanceImport, ...]
    limits: tuple[SourceLimits, ...]
    #: Where a file and a service have numbers that can be about the same posts. Both count.
    overlaps: tuple[Overlap, ...]
    channels: tuple[CampaignMetrics, ...]
    #: How many of them report something about themselves.
    reporting: int
    total: CampaignMetrics | None
    days: tuple[DayResult, ...]
    texts: tuple[TextResult, ...]
    unknown_tags: tuple[str, ...]
    unknown_rows: int
    targets: tuple[TargetResult, ...]
    tests: tuple[TestPlan, ...]


@dataclass(frozen=True)
class Side:
    """One of two texts in a comparison."""

    text: TextResult
    hits: float | None
    base: int | None

    @property
    def share(self) -> float | None:
        return self.hits / self.base if self.hits is not None and self.base else None


@dataclass(frozen=True)
class TextComparison:
    """Two texts by one rate, and whether there is enough to say something about them.

    ``needed`` is the sample size of a test that starts from the first text's rate and looks
    for a difference of ``lift``. Below it the state is ``not_enough``, whatever the numbers
    look like: early leaders often lose their lead.
    """

    rate: Rate
    lift: float
    first: Side
    second: Side
    needed: int | None
    state: Literal["no_data", "not_enough", "no_difference", "first", "second"]
    #: How often chance alone gives such a difference. Only when there is enough.
    p_value: float | None


class ResultsService:
    def __init__(self, store: PerformanceStore, campaigns: CampaignStore) -> None:
        self._store = store
        self._campaigns = campaigns

    # ------------------------------------------------------------------ #
    # Importing
    # ------------------------------------------------------------------ #
    def preview(
        self, scope: Scope, campaign_id: str, data: bytes, *, day_first: bool | None = None
    ) -> Preview:
        """Read a file and say what was understood, without saving it.

        Raises:
            UnclearDatesFileError: if ``day_first`` has to be given.
            UnreadableFileError: if the file cannot be understood as a whole.
        """
        self._campaigns.get(scope, campaign_id)
        table = _read(data, day_first)
        rows = table.rows
        by_channel: dict[str, list[PerformanceRow]] = {}
        for row in rows:
            by_channel.setdefault(row.channel.casefold(), []).append(row)
        tagged: dict[str, list[PerformanceRow]] = {}
        for row in rows:
            if row.tag:
                tagged.setdefault(row.tag.casefold(), []).append(row)
        known = self.texts_named(scope, campaign_id, tagged)
        return Preview(
            columns=table.columns,
            missing=tuple(m for m in MEASURES if m not in table.columns),
            unused=table.unused,
            rows=len(rows),
            first_day=min((row.day for row in rows), default=None),
            last_day=max((row.day for row in rows), default=None),
            channels=tuple(
                totals(group).model_copy(update={"name": group[0].channel})
                for _, group in sorted(by_channel.items())
            ),
            total=totals(rows) if rows else None,
            skipped=table.skipped,
            replaced=self._store.replaced(scope, campaign_id, rows),
            same=self._store.same(scope, campaign_id, rows) if rows else None,
            overlaps=find_overlaps(
                ((row.channel, row.tag, row) for row in rows),
                self._store.service_rows(scope, campaign_id),
            ),
            matched=sum(len(group) for tag, group in tagged.items() if tag in known),
            unknown_tags=tuple(sorted(set(tagged) - set(known)))[:MAX_NAMED_TAGS],
        )

    def add(
        self,
        scope: Scope,
        campaign_id: str,
        data: bytes,
        *,
        name: str,
        day_first: bool | None = None,
    ) -> PerformanceImport:
        """Save the rows of a file, read as in :meth:`preview`.

        Raises:
            ConflictError: if the same rows are here already, and all of them count.
            UnreadableFileError: if nothing in the file can be read.
        """
        self._campaigns.get(scope, campaign_id)
        table = _read(data, day_first)
        if not table.rows:
            raise UnreadableFileError("No row of this file can be read, so nothing was saved.")
        return self._store.add(
            scope, campaign_id, name=_file_name(name), rows=table.rows, skipped=len(table.skipped)
        )

    def delete(self, scope: Scope, campaign_id: str, import_id: str) -> None:
        self._store.delete(scope, campaign_id, import_id)

    # ------------------------------------------------------------------ #
    # Reading
    # ------------------------------------------------------------------ #
    def view(self, scope: Scope, campaign_id: str) -> Results:
        measurement = self._store.measurement(scope, campaign_id)
        imports = tuple(self._store.imports(scope, campaign_id))
        reported = self._store.sums(scope, campaign_id, "channel")
        visits = self._store.visits(scope, campaign_id, "channel")
        tags = self._tags(scope, campaign_id)
        texts = self._text_results(scope, campaign_id, tags)
        unknown = sorted(set(tags) - {text.tag for text in texts})
        named = [_metrics(group) for _, group in sorted(_paired(reported, visits).items())]
        total = _total(reported, visits)
        limits = _standing_limits(imports)
        return Results(
            imports=imports,
            limits=limits,
            overlaps=self._overlaps(scope, campaign_id, imports),
            channels=tuple(named),
            reporting=len(reported),
            total=total,
            days=self._days(scope, campaign_id, imports),
            texts=texts,
            unknown_tags=tuple(unknown[:MAX_NAMED_TAGS]),
            unknown_rows=sum(tags[tag].rows for tag in unknown),
            targets=_against_targets(measurement, total, reported, limits),
            tests=_test_plans([*named, *([total] if total and len(named) > 1 else [])]),
        )

    def _overlaps(
        self, scope: Scope, campaign_id: str, imports: Sequence[PerformanceImport]
    ) -> tuple[Overlap, ...]:
        if not any(entry.source in TOTAL_SOURCES for entry in imports):
            return ()
        files = self._store.file_sums(scope, campaign_id)
        return find_overlaps(
            ((part.name, part.tag, part.known) for part in files),
            self._store.service_rows(scope, campaign_id),
        )

    def of_visits(
        self, rows: Sequence[SiteRow]
    ) -> tuple[tuple[CampaignMetrics, ...], CampaignMetrics | None]:
        """Website rows that are not saved yet, by channel and together."""
        channels = _added(rows, lambda row: row.channel)
        named = [_metrics(group) for _, group in sorted(_paired((), channels).items())]
        return tuple(named), _total((), channels)

    def texts_of_visits(
        self, scope: Scope, campaign_id: str, rows: Sequence[SiteRow]
    ) -> tuple[TextResult, ...]:
        """The same by the text that a link names."""
        groups = _paired((), _added(rows, lambda row: row.tag))
        return self._text_results(scope, campaign_id, groups)

    def _text_results(
        self, scope: Scope, campaign_id: str, tags: Mapping[str, _Group]
    ) -> tuple[TextResult, ...]:
        """The groups that name a text, in the order of the campaign."""
        texts = self.texts_named(scope, campaign_id, tags)
        order = [item.id for item, _ in self._campaigns.items(scope, campaign_id)]
        results = [_text_result(tag, text, tags[tag]) for tag, text in texts.items()]
        return tuple(
            sorted(results, key=lambda t: (order.index(t.item.id), t.part.number, t.version))
        )

    def compare(
        self,
        scope: Scope,
        campaign_id: str,
        *,
        first: str,
        second: str,
        rate: Rate,
        lift: float,
    ) -> TextComparison:
        """Two texts, or two versions of one, by one of the rates.

        Raises:
            NotFoundError: if one of them has no imported row.
            ConfigurationError: if both are the same.
        """
        if first.casefold() == second.casefold():
            raise ConfigurationError("Choose two different texts to compare.")
        self._campaigns.get(scope, campaign_id)
        tags = self._tags(scope, campaign_id)
        texts = self.texts_named(scope, campaign_id, tags)
        sides = []
        for tag in (first.casefold(), second.casefold()):
            if tag not in texts:
                raise NotFoundError(f"There are no imported numbers for {tag!r}.")
            result = _text_result(tag, texts[tag], tags[tag])
            hits, base = _share_of(result.metrics, rate)
            sides.append(Side(result, hits, base))
        return _compared(sides[0], sides[1], rate, lift)

    def _tags(self, scope: Scope, campaign_id: str) -> dict[str, _Group]:
        """The rows that name something, by the name."""
        groups = _paired(
            self._store.sums(scope, campaign_id, "tag"),
            self._store.visits(scope, campaign_id, "tag"),
        )
        return {tag: group for tag, group in groups.items() if tag}

    def _days(
        self, scope: Scope, campaign_id: str, imports: Sequence[PerformanceImport]
    ) -> tuple[DayResult, ...]:
        """Every day with a number. A service that was asked for a day and counted nothing says
        0 with that, unless it held something back or was not done with the day."""
        groups = _paired(
            self._store.sums(scope, campaign_id, "day"),
            self._store.visits(scope, campaign_id, "day"),
        )
        for day, known in _asked_days(imports).items():
            group = groups.setdefault(day, _Group(day)) if known else groups.get(day)
            if known and group is not None and group.visits is None:
                group.visits = SiteSum(name=day, rows=0, visits=0, key_events=0)
        return tuple(
            DayResult(_metrics(group), group.reported.channels if group.reported else 0)
            for _, group in sorted(groups.items())
        )

    def texts_named(
        self, scope: Scope, campaign_id: str, tags: Iterable[str]
    ) -> dict[str, KnownText]:
        """The texts of this campaign that the tags name. Other tags are left out."""
        items = {
            item.name: (item, newest) for item, newest in self._campaigns.items(scope, campaign_id)
        }
        parts: dict[tuple[str, int], list[Part]] = {}
        found = {}
        for text in tags:
            tag = read_tag(text)
            if tag is None or tag.item not in items:
                continue
            item, newest = items[tag.item]
            if tag.version > newest.number:
                continue
            key = (item.id, tag.version)
            if key not in parts:
                version = (
                    newest
                    if tag.version == newest.number
                    else self._campaigns.version(scope, item, tag.version)
                )
                parts[key] = parts_of(version.artifact)
            if tag.part <= len(parts[key]):
                found[text] = KnownText(item, tag.version, parts[key][tag.part - 1])
        return found

    # ------------------------------------------------------------------ #
    # Targets and the landing page
    # ------------------------------------------------------------------ #
    def set_target(
        self, scope: Scope, campaign_id: str, metric: Metric, value: float | None
    ) -> None:
        """Set a target, or remove it with ``None``.

        Raises:
            ConfigurationError: if the value is impossible for this metric.
        """
        if value is not None and metric in ("ctr", "cvr") and value > 1:
            raise ConfigurationError("A rate is a share: 0.025 stands for 2.5%, and 1 for all.")
        self._store.set_target(scope, campaign_id, metric, value)

    def landing_url(self, scope: Scope, campaign_id: str) -> str:
        return self._store.measurement(scope, campaign_id).landing_url

    def set_landing_url(self, scope: Scope, campaign_id: str, url: str) -> None:
        """Set the page that the campaign's links lead to, or remove it with an empty text.

        Raises:
            InvalidAddressError: if it is not an address that people can open.
        """
        self._store.set_landing_url(scope, campaign_id, landing_address(url) if url.strip() else "")


def _read(data: bytes, day_first: bool | None) -> PerformanceTable:
    if data.startswith(b"PK\x03\x04"):  # an .xlsx is a zip file
        raise UnreadableFileError(
            "This is an Excel workbook. Save the sheet as CSV and import that file."
        )
    try:
        return read_dated_performance(
            decode_text(data), day_first=day_first, max_rows=MAX_ROWS_PER_IMPORT
        )
    except TooManyRowsError as exc:
        raise UnreadableFileError(
            f"The file has {exc.rows:,} rows; the limit is {MAX_ROWS_PER_IMPORT:,}. "
            "Export fewer days at once, or add up the rows of a day."
        ) from None
    except UnclearDatesError as exc:
        raise UnclearDatesFileError(f"{exc}. Say how to read it.", example=exc.example) from None
    except ValueError as exc:
        # The message can repeat a cell, which can be as long as the file.
        raise UnreadableFileError(_sentence(str(exc)[:_MESSAGE_CHARS])) from None


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _file_name(name: str) -> str:
    """The name to show for a file: its last part, on one line."""
    shown = "".join(c for c in name if c.isprintable()).replace("\\", "/").rpartition("/")[2]
    return shown.strip()[:200] or "Import"


@dataclass
class _Group:
    """The two kinds of numbers about one channel, day or text."""

    name: str
    reported: Summed | None = None
    visits: SiteSum | None = None

    @property
    def rows(self) -> int:
        return sum(part.rows for part in (self.reported, self.visits) if part is not None)


def _paired(reported: Iterable[Summed], visits: Iterable[SiteSum]) -> dict[str, _Group]:
    """Both kinds together, by the name in small letters."""
    groups: dict[str, _Group] = {}
    for own in reported:
        groups.setdefault(own.name.casefold(), _Group(own.name)).reported = own
    for site in visits:
        groups.setdefault(site.name.casefold(), _Group(site.name)).visits = site
    return groups


def _added(rows: Iterable[SiteRow], name: Callable[[SiteRow], str]) -> list[SiteSum]:
    groups: dict[str, list[SiteRow]] = {}
    for row in rows:
        groups.setdefault(name(row).casefold(), []).append(row)
    return [
        SiteSum(
            name=name(group[0]),
            rows=len(group),
            visits=sum(row.visits for row in group),
            key_events=sum(row.key_events for row in group),
        )
        for group in groups.values()
    ]


def _metrics(group: _Group, name: str | None = None) -> CampaignMetrics:
    shown = group.name if name is None else name
    return _beside(metrics_of(shown, group.reported or Counts()), group.visits)


def _beside(reported: ChannelMetrics, visits: SiteSum | None) -> CampaignMetrics:
    if visits is None:
        return CampaignMetrics(**reported.model_dump())
    each = visits.key_events / visits.visits if visits.visits else None
    return CampaignMetrics(
        **reported.model_dump(),
        visits=visits.visits,
        key_events=round(visits.key_events, 2),
        key_events_per_visit=None if each is None else round(each, 4),
    )


def _total(reported: Sequence[Summed], visits: Sequence[SiteSum]) -> CampaignMetrics | None:
    """Each kind over the channels that have it: one says nothing about a gap in the other."""
    if not reported and not visits:
        return None
    site = SiteSum(
        name="",
        rows=sum(s.rows for s in visits),
        visits=sum(s.visits for s in visits),
        key_events=sum(s.key_events for s in visits),
    )
    counts = add_up(reported) if reported else Counts()
    return _beside(metrics_of("Total", counts), site if visits else None)


def _asked_days(imports: Sequence[PerformanceImport]) -> dict[str, bool]:
    """The days that a service was asked for visits of, and whether silence about one means 0."""
    days: dict[str, bool] = {}
    for entry in reversed(imports):  # the newest answer about a day counts
        if entry.source not in VISIT_SOURCES:
            continue
        gaps = [limit for limit in entry.limits if limit.kind in _INCOMPLETE]
        for day in _days_of(entry):
            days[day.isoformat()] = not any(_is_about(limit, day) for limit in gaps)
    return days


def _days_of(entry: PerformanceImport) -> list[date]:
    number = (entry.last_day - entry.first_day).days + 1
    return [entry.first_day + timedelta(days=day) for day in range(number)]


def _standing_limits(imports: Sequence[PerformanceImport]) -> tuple[SourceLimits, ...]:
    """The limits of the answers about visits that count. For a day that a newer answer is about,
    what was said of the older one does not matter any more."""
    names: dict[Source, str] = {}
    standing: dict[Source, dict[str, Limit]] = {}
    answered: dict[Source, set[date]] = {}
    for entry in imports:  # the newest first
        if entry.source not in VISIT_SOURCES:
            continue
        days = set(_days_of(entry))
        counting = days - answered.setdefault(entry.source, set())
        answered[entry.source] |= days
        for limit in entry.limits:
            if any(_is_about(limit, day) for day in counting):
                names.setdefault(entry.source, entry.name)
                kinds = standing.setdefault(entry.source, {})
                kinds[limit.kind] = _harder(kinds.get(limit.kind, limit), limit)
    return tuple(
        SourceLimits(source, names[source], tuple(kinds.values()))
        for source, kinds in standing.items()
    )


def _is_about(limit: Limit, day: date) -> bool:
    if limit.kind == "unfinished":
        return limit.day is None or day >= limit.day
    if limit.kind == "cut":
        return limit.day is None or day < limit.day
    return True


def _harder(one: Limit, other: Limit) -> Limit:
    """Which of two limits of one kind leaves less to trust: the one that does not say how
    much it is about, or else the one that is about more."""
    if one.kind == "sampled":
        return min(one, other, key=lambda limit: -1 if limit.share is None else limit.share)
    if one.day is not None and other.day is not None:
        by_day = sorted((one, other), key=lambda limit: limit.day or date.min)
        return by_day[0] if one.kind == "unfinished" else by_day[1]
    return one if one.day is None else other


def _text_result(tag: str, text: KnownText, group: _Group) -> TextResult:
    return TextResult(tag, *text, _metrics(group, text.part.label))


def _against_targets(
    measurement: Measurement,
    total: CampaignMetrics | None,
    channels: Sequence[Summed],
    limits: Sequence[SourceLimits],
) -> tuple[TargetResult, ...]:
    can_be_more = any(limit.kind in _INCOMPLETE for group in limits for limit in group.limits)
    results = []
    for metric in METRICS:
        if (target := measurement.targets.get(metric)) is None:
            continue
        measured: float | None = getattr(total, metric) if total else None
        known: float | None = None
        missing: tuple[str, ...] = ()
        if measured is None and metric in MEASURES:
            known = _known(metric, channels)
            missing = tuple(c.name for c in channels if getattr(c, metric) is None)
        elif can_be_more and metric in SITE_MEASURES:
            measured, known = None, measured
        state: Literal["met", "not_met", "no_data"] = "no_data"
        value = known if measured is None else measured
        if value is not None:
            ceiling = metric in COSTS
            met = value <= target if ceiling else value >= target
            # The total is at least the known part: a ceiling that this exceeds stays
            # exceeded, and a goal that it reaches stays reached.
            if measured is not None or met != ceiling:
                state = "met" if met else "not_met"
        results.append(TargetResult(metric, target, measured, state, known, missing))
    return tuple(results)


def _known(metric: Metric, channels: Sequence[Summed]) -> float | None:
    """What the rows with this number add up to, rounded as a total is."""
    known = [v for c in channels if (v := getattr(c.known, metric)) is not None]
    if not known:
        return None
    value: float = getattr(metrics_of("", Counts(**{metric: sum(known)})), metric)
    return value


def _share_of(metrics: CampaignMetrics, rate: Rate) -> tuple[float | None, int | None]:
    if rate == "click":
        return metrics.clicks, metrics.impressions
    if rate == "key_event":
        return metrics.key_events, metrics.visits
    return metrics.conversions, metrics.clicks


def _needed(share: float, lift: float) -> int | None:
    """The size of each variant, or ``None`` if the rate is 0 or cannot grow by ``lift``."""
    return sample_size(share, lift) if share > 0 and share * (1 + lift) < 1 else None


def _test_plans(rows: Sequence[CampaignMetrics]) -> tuple[TestPlan, ...]:
    plans = []
    for rate in RATES:
        for row in rows:
            hits, base = _share_of(row, rate)
            if not hits or not base or hits >= base:  # no rate that a test could start from
                continue
            sizes = tuple(SampleSize(lift, _needed(hits / base, lift)) for lift in LIFTS)
            plans.append(TestPlan(row.name, rate, hits, base, sizes))
    return tuple(plans)


def _compared(first: Side, second: Side, rate: Rate, lift: float) -> TextComparison:
    shares = (first.share, second.share)
    if shares[0] is None or shares[1] is None or max(shares[0], shares[1]) > 1:
        # There can be more conversions than clicks, or key events than visits: no share.
        return TextComparison(rate, lift, first, second, None, "no_data", None)
    needed = _needed(shares[0], lift)
    smallest = min(first.base or 0, second.base or 0)
    if needed is None or smallest < needed:
        return TextComparison(rate, lift, first, second, needed, "not_enough", None)
    p_value = two_sided_p(first.hits or 0, first.base or 0, second.hits or 0, second.base or 0)
    state: Literal["no_difference", "first", "second"] = "no_difference"
    if p_value < ALPHA:
        state = "first" if shares[0] > shares[1] else "second"
    return TextComparison(rate, lift, first, second, needed, state, p_value)
