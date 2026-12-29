"""Contracts of the analytics agents: experiments, performance and conversion advice."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from statistics import NormalDist
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from ...domain.performance import MEASURES, Counts, Measure, PerformanceRow
from ...domain.provenance import Basis, Claim
from ...domain.tables import (
    UnclearDatesError,
    day_comes_first,
    decimal_mark,
    parse_day,
    parse_number,
    parse_whole_number,
    read_table,
)
from ..fields import (
    ByCode,
    ChecklistItem,
    Long,
    Short,
    Text,
    cell,
    checklist_markdown,
    clip,
    context_of,
    failed_checks,
)

EXPERIMENTS_KIND = "analytics.experiment_plan@1"
PERFORMANCE_KIND = "analytics.performance@1"
CRO_KIND = "analytics.cro@1"
ALPHA = 0.05
POWER = 0.8


def sample_size(baseline: float, relative_lift: float) -> int:
    """Visitors per variant to detect ``relative_lift`` over ``baseline`` (two-sided,
    two-proportion z-test, alpha 0.05, power 0.8).

    Raises:
        ValueError: if the baseline is so small that no difference can be computed.
    """
    p1 = baseline
    p2 = min(p1 * (1 + relative_lift), max(0.999, (1 + p1) / 2))
    if (p2 - p1) ** 2 == 0:
        raise ValueError(f"a rate of {baseline} is too small to plan a test for")
    z_alpha = NormalDist().inv_cdf(1 - ALPHA / 2)
    z_beta = NormalDist().inv_cdf(POWER)
    pooled = (p1 + p2) / 2
    numerator = (
        z_alpha * math.sqrt(2 * pooled * (1 - pooled))
        + z_beta * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
    ) ** 2
    return math.ceil(numerator / (p2 - p1) ** 2)


class Experiment(BaseModel):
    name: Short
    hypothesis: Text
    control: Text
    variant: Text
    primary_metric: Short
    #: The current conversion rate of the primary metric (0-1). An assumption
    #: unless it comes from the user's performance data.
    baseline_rate: float = Field(gt=0.0, lt=1.0)
    #: The smallest relative lift worth detecting, e.g. 0.1 for +10%.
    minimum_detectable_effect: float = Field(gt=0.0, le=1.0)
    sample_size_per_variant: ByCode[int] = 0
    #: Set by code when the baseline came from the user's performance data.
    baseline_measured: ByCode[bool] = False


class ExperimentPlan(BaseModel):
    experiments: list[Experiment] = Field(min_length=1, max_length=4)
    #: "measured" only when baselines came from the user's performance data.
    baseline_source: ByCode[Literal["assumed", "measured"]] = "assumed"

    @model_validator(mode="after")
    def _size(self, info: ValidationInfo) -> ExperimentPlan:
        # The agent always passes "measured_rates" (empty without data), so on that path
        # code decides every flag: a model can never mark its own guess as measured. With
        # the user's data, click and conversion baselines are set from the measured rates.
        # Re-reading a stored artifact (no context) keeps the flags code set before.
        context = context_of(info)
        if "measured_rates" in context:
            measured: dict[str, float] = context["measured_rates"] or {}
            for experiment in self.experiments:
                metric = experiment.primary_metric.casefold()
                rate = measured.get("ctr") if "click" in metric else None
                rate = measured.get("cvr") if rate is None and "conver" in metric else rate
                experiment.baseline_measured = rate is not None and 0 < rate < 1
                if experiment.baseline_measured and rate is not None:
                    experiment.baseline_rate = rate
        all_measured = all(e.baseline_measured for e in self.experiments)
        self.baseline_source = "measured" if all_measured else "assumed"
        for experiment in self.experiments:
            experiment.sample_size_per_variant = sample_size(
                experiment.baseline_rate, experiment.minimum_detectable_effect
            )
        return self

    def claims(self) -> tuple[Claim, ...]:
        return tuple(
            Claim(
                statement=(
                    f"Baseline {e.primary_metric} for '{e.name}' assumed at "
                    f"{e.baseline_rate:.1%}; replace it with your measured rate."
                ),
                basis=Basis.MODEL_ASSUMPTION,
            )
            for e in self.experiments
            if not e.baseline_measured
        )

    def digest(self) -> str:
        return "; ".join(
            f"{e.name}: {e.primary_metric}, {e.sample_size_per_variant:,} per variant"
            for e in self.experiments
        )

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {cell(e.name)} | {cell(e.primary_metric)} | {e.baseline_rate:.1%} | "
            f"+{e.minimum_detectable_effect:.0%} | {e.sample_size_per_variant:,} |"
            for e in self.experiments
        )
        details = "\n".join(
            f"- **{e.name}:** {e.hypothesis} Control: {e.control} Variant: {e.variant}"
            for e in self.experiments
        )
        note = (
            "Baselines are assumptions; replace them with measured rates."
            if self.baseline_source == "assumed"
            else "Baselines come from your performance data."
        )
        return (
            "| Experiment | Primary metric | Baseline | Detect | Sample per variant |\n"
            "| --- | --- | --- | --- | --- |\n"
            + rows
            + f"\n\nSample sizes: two-sided test, alpha {ALPHA}, power {POWER:.0%}. {note}\n\n"
            + details
        )


def two_sided_p(hits_a: float, base_a: int, hits_b: float, base_b: int) -> float:
    """How often chance alone gives two shares that differ this much (two-proportion z-test,
    the one that :func:`sample_size` plans for)."""
    pooled = (hits_a + hits_b) / (base_a + base_b)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / base_a + 1 / base_b))
    if spread == 0:  # nobody did it, or everybody: no difference to explain
        return 1.0
    return 2 * NormalDist().cdf(-abs(hits_a / base_a - hits_b / base_b) / spread)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or not denominator:
        return None
    return round(numerator / denominator, 4)


class ChannelMetrics(BaseModel):
    """Counts and what follows from them. A number that was not measured is ``None``."""

    name: str
    impressions: int | None = Field(default=None, ge=0)
    clicks: int | None = Field(default=None, ge=0)
    #: Attribution models report fractions of a conversion.
    conversions: int | float | None = Field(default=None, ge=0)
    spend: float | None = Field(default=None, ge=0)
    revenue: float | None = Field(default=None, ge=0)
    ctr: float | None = None
    cvr: float | None = None
    cpc: float | None = None
    cpa: float | None = None
    roas: float | None = None

    @model_validator(mode="after")
    def _compute(self) -> ChannelMetrics:
        self.ctr = _ratio(self.clicks, self.impressions)
        self.cvr = _ratio(self.conversions, self.clicks)
        self.cpc = _ratio(self.spend, self.clicks)
        self.cpa = _ratio(self.spend, self.conversions)
        self.roas = _ratio(self.revenue, self.spend)
        return self


_COLUMNS = {
    "name": ("channel", "campaign", "name", "source"),
    "impressions": ("impressions", "impr"),
    "clicks": ("clicks", "link clicks"),
    "conversions": ("conversions", "purchases", "leads", "signups", "key events"),
    "spend": ("spend", "cost", "amount spent"),
    "revenue": (
        "revenue",
        "sales",
        "conversion value",
        "conv. value",
        "purchases conversion value",
        "purchase revenue",
        "total revenue",
    ),
}
#: Columns that an import into a campaign reads in addition. A file of one campaign names the
#: campaign in every row, so for the channel it comes last.
_DATED_COLUMNS = {
    "name": (
        "channel",
        "platform",
        "publisher platform",
        "utm_source",
        "source",
        "session source",
        "session source / medium",
        "session default channel group",
        "campaign type",
        "campaign",
        "campaign name",
        "name",
    ),
    "day": ("date", "day"),
    "tag": ("utm_content", "content", "ad content", "session manual ad content"),
}
#: Exports add a unit or a point: "Amount spent (EUR)", "Impr.".
_HEADER_NOISE_RE = re.compile(r"\s*(?:\([^()]*\)|\.)$")
#: More columns than any export has.
MAX_COLUMNS = 200
#: Names are shown in tables. Nothing longer is a header, a channel or the tag of a link.
MAX_LABEL_CHARS = 120
#: No campaign counts more than this, and the database could not store it.
MAX_VALUE = 1e12
#: Nothing real is smaller, except 0. A cost divided by such a number would be endless.
MIN_VALUE = 1e-6
#: A file with more names than this has something else in the column, such as a link or an id.
MAX_CHANNELS = 1_000
#: The row that exports add below the data. Counting it would double every total.
_TOTAL_ROW_RE = re.compile(r"(?:grand )?totals?(?:\s*[:(].*)?", re.IGNORECASE)
#: "Total - all campaigns" is such a row too, but "Total-Energies" is a name.
_MAYBE_TOTAL_RE = re.compile(r"(?:grand )?totals?\s*-.*", re.IGNORECASE)


@dataclass(frozen=True)
class _Table:
    """The cells of a performance CSV by what they mean, before any of them is read."""

    headers: list[str]
    #: Which column of the file has each field.
    columns: dict[str, int]
    #: The decimal mark of the whole file.
    mark: str
    records: list[dict[str, str]]


def _read_columns(
    text: str,
    notation: Sequence[tuple[int, str]],
    known: Mapping[str, Sequence[str]],
    max_rows: int | None = None,
) -> _Table:
    separator, table = read_table(text, max_rows)
    if not table:
        raise ValueError("performance CSV has no data rows")
    if len(table[0]) > MAX_COLUMNS:
        raise ValueError(f"performance CSV has more than {MAX_COLUMNS} columns")
    exact: dict[str, int] = {}
    rough: dict[str, int] = {}
    for index, name in enumerate(table[0]):  # the first of two columns with one name counts
        exact.setdefault(name.casefold(), index)
        if len(name) <= MAX_LABEL_CHARS:
            rough.setdefault(_HEADER_NOISE_RE.sub("", name.casefold()), index)
    columns = {
        field: found[0]
        for field, aliases in known.items()
        if (found := [names[a] for names in (exact, rough) for a in aliases if a in names])
    }
    records = [
        {field: row[index] if index < len(row) else "" for field, index in columns.items()}
        for row in table[1:]
    ]
    measures = {field: index for field, index in columns.items() if field in MEASURES}
    fields = {index: field for field, index in measures.items()}
    whole = [r[f] for r in records for f in ("impressions", "clicks") if f in measures]
    amounts = [r[f] for r in records for f in measures]
    whole += [cell for index, cell in notation if fields.get(index) in ("impressions", "clicks")]
    amounts += [cell for index, cell in notation if index in fields]
    try:
        mark = decimal_mark(amounts, whole, separator)
    except ValueError as exc:
        raise ValueError(f"performance CSV: {exc}") from exc
    return _Table(table[0], columns, mark, records)


def parse_performance_csv(
    text: str, notation: Sequence[tuple[int, str]] = ()
) -> list[ChannelMetrics]:
    """Rows of channel metrics from a CSV with a header row. Revenue is optional.

    The separator and the way numbers are written are taken from the file, so
    ``12,50`` in a semicolon-separated export is 12.5. A final "Total" row is left out.

    Args:
        text: the CSV, or its first rows if the file was cut.
        notation: numbers from the rows that were cut, as (column index, cell). They only
            show how the file writes numbers.

    Raises:
        ValueError: with the missing columns, or the first malformed row.
    """
    table = _read_columns(text, notation, _COLUMNS)
    missing = [f for f in _COLUMNS if f not in table.columns and f != "revenue"]
    if missing:
        raise ValueError(f"performance CSV is missing column(s): {', '.join(missing)}")
    rows = []
    for number, record in enumerate(table.records, start=2):
        optional = () if record.get("revenue") else ("revenue",)
        try:
            rows.append(
                ChannelMetrics(
                    name=record["name"] or f"row {number}",
                    **_measures(record, table.mark, without=optional),
                )
            )
        except ValueError as exc:
            raise ValueError(f"performance CSV row {number} is not valid: {exc}") from exc
    if not rows:
        raise ValueError("performance CSV has no data rows")
    total_rows = _total_rows([(r.name, r.impressions, r.clicks) for r in rows])
    return [r for number, r in enumerate(rows) if number not in total_rows] or rows


def _total_rows(rows: Sequence[tuple[str, int | None, int | None]]) -> set[int]:
    """The places of the rows that add up the others, from (name, impressions, clicks)."""
    found = {n for n, (name, *_) in enumerate(rows) if _TOTAL_ROW_RE.fullmatch(name)}
    maybe = {n for n, (name, *_) in enumerate(rows) if _MAYBE_TOTAL_RE.fullmatch(name)}
    named = [row for n, row in enumerate(rows) if n not in found | maybe]
    sums = (sum(row[1] or 0 for row in named), sum(row[2] or 0 for row in named))
    return found | {n for n in maybe if rows[n][1:] == sums}


def _measures(record: dict[str, str], mark: str, without: Collection[str] = ()) -> dict[str, Any]:
    """The numbers of a row by field, except those of the fields in ``without``."""
    values: dict[str, Any] = {}
    for field in MEASURES:
        if field not in record or field in without:
            continue
        parse: Callable[[str, str], float] = (
            parse_whole_number if field in ("impressions", "clicks") else parse_number
        )
        try:
            value = parse(record[field], mark)
            if value > MAX_VALUE:
                raise ValueError(f"{record[field]!r} is too large")
            if 0 < value < MIN_VALUE:
                raise ValueError(f"{record[field]!r} is too small")
        except ValueError as exc:
            raise ValueError(f"{field}: {exc}") from exc
        is_count = field in ("impressions", "clicks", "conversions")
        values[field] = int(value) if is_count and value == int(value) else value
    return values


@dataclass(frozen=True)
class SkippedRow:
    """A row that is not in the numbers. ``number`` counts as a spreadsheet does."""

    number: int
    reason: str


@dataclass(frozen=True)
class PerformanceTable:
    """A dated performance CSV as it was understood."""

    #: The header in the file of ``day``, ``channel``, ``tag`` and the measures it has.
    columns: dict[str, str]
    #: The headers that nothing was read from.
    unused: tuple[str, ...]
    rows: tuple[PerformanceRow, ...]
    skipped: tuple[SkippedRow, ...]


def read_dated_performance(
    text: str, *, day_first: bool | None = None, max_rows: int | None = None
) -> PerformanceTable:
    """The rows of a campaign's CSV, each for one day and channel.

    It is as exact as :func:`parse_performance_csv`, but a file may have fewer columns, and a
    row that cannot be read is skipped with the reason. An empty cell and a missing column are
    ``None``.

    Args:
        text: the whole file.
        day_first: how to read ``03/04/2026``, if the file does not show it by itself.
        max_rows: how many rows the file may have.

    Raises:
        TooManyRowsError: if it has more.
        UnclearDatesError: if the file does not show it and ``day_first`` is ``None``.
        ValueError: if a needed column is missing, the file mixes two notations, or nearly
            every row has a channel of its own.
    """
    table = _read_columns(text, (), {**_COLUMNS, **_DATED_COLUMNS}, max_rows)
    if "day" not in table.columns:
        raise ValueError(f'the file has no column "date" (or "day"). {_RENAME}')
    if "name" not in table.columns:
        raise ValueError(f'the file has no column "channel" (or "platform"). {_RENAME}')
    if not any(field in table.columns for field in MEASURES):
        raise ValueError(f"the file has none of the columns {', '.join(MEASURES)}")
    try:
        first = day_comes_first(record["day"] for record in table.records)
    except UnclearDatesError:
        if day_first is None:
            raise
        first = day_first
    rows: list[tuple[int, PerformanceRow]] = []
    skipped = []
    for number, record in enumerate(table.records, start=2):
        if _TOTAL_ROW_RE.fullmatch(record["day"]):
            skipped.append(SkippedRow(number, _TOTAL_REASON))
            continue
        try:
            rows.append((number, _dated_row(record, table.mark, first)))
        except ValueError as exc:
            total = _TOTAL_ROW_RE.fullmatch(record["name"])
            # The reason repeats the cell, which can be as long as the file.
            skipped.append(SkippedRow(number, _TOTAL_REASON if total else clip(str(exc), 200)))
    total_rows = _total_rows([(row.channel, row.impressions, row.clicks) for _, row in rows])
    skipped += [SkippedRow(rows[n][0], _TOTAL_REASON) for n in total_rows]
    headers = [clip(_one_line(header), MAX_LABEL_CHARS) for header in table.headers]
    channels = len({row.channel.casefold() for _, row in rows})
    if channels > MAX_CHANNELS:
        raise ValueError(
            f'the column "{headers[table.columns["name"]]}" has {channels:,} different names; '
            f"the limit is {MAX_CHANNELS:,}. Give the column with the channel the heading "
            '"channel"'
        )
    used = set(table.columns.values())
    return PerformanceTable(
        columns={
            "channel" if field == "name" else field: headers[index]
            for field, index in table.columns.items()
        },
        unused=tuple(h for i, h in enumerate(headers) if i not in used and h),
        rows=tuple(row for n, (_, row) in enumerate(rows) if n not in total_rows),
        skipped=tuple(sorted(skipped, key=lambda row: row.number)),
    )


_RENAME = "If the column has another name, change its heading"
_TOTAL_REASON = "a total. The rows above it are counted already"


def _dated_row(record: dict[str, str], mark: str, day_first: bool) -> PerformanceRow:
    if not record["day"]:
        raise ValueError("no date")
    if not record["name"]:
        raise ValueError("no channel")
    empty = [field for field in MEASURES if not record.get(field)]
    if len(empty) == len(MEASURES):
        raise ValueError("no numbers")
    values = _measures(record, mark, without=empty)
    for field, value in values.items():
        if value < 0:
            raise ValueError(f"{field}: {record[field]!r} is below 0")
    return PerformanceRow(
        day=parse_day(record["day"], day_first),
        channel=_label(record["name"], "channel"),
        tag=_label(record.get("tag", ""), "content"),
        **values,
    )


def _one_line(cell: str) -> str:
    """A text from the file without line breaks and without characters that nobody sees."""
    return " ".join("".join(c if c.isprintable() else " " for c in cell).split())


def _label(cell: str, field: str) -> str:
    """A name from the file."""
    text = _one_line(cell)
    if len(text) > MAX_LABEL_CHARS:
        raise ValueError(f"{field}: longer than {MAX_LABEL_CHARS} characters")
    return text


def _tidy(value: float) -> int | float:
    """``value`` without the noise of adding fractions: 19.5, and 19 instead of 19.0."""
    rounded = float(f"{value:.12g}")
    return int(rounded) if rounded.is_integer() else rounded


def metrics_of(name: str, counts: Counts) -> ChannelMetrics:
    """Counts that were added up elsewhere, with the metrics that follow from them."""
    return ChannelMetrics(
        name=name,
        impressions=counts.impressions,
        clicks=counts.clicks,
        conversions=None if counts.conversions is None else _tidy(counts.conversions),
        spend=None if counts.spend is None else round(counts.spend, 2),
        revenue=None if counts.revenue is None else round(counts.revenue, 2),
    )


def add_up(rows: Iterable[Counts | ChannelMetrics]) -> Counts:
    """The rows together. A number that one of them does not have is missing in the sum too."""
    listed = list(rows)

    def add(field: Measure) -> Any:
        values = [getattr(row, field) for row in listed]
        return None if None in values else sum(values)

    return Counts(**{field: add(field) for field in MEASURES})


def totals(rows: Iterable[Counts | ChannelMetrics]) -> ChannelMetrics:
    return metrics_of("Total", add_up(rows))


class PerformanceNarrative(BaseModel):
    """What the model writes about the computed metrics (it never computes them)."""

    summary: Long
    insights: list[Text] = Field(min_length=2, max_length=5)
    recommendations: list[Text] = Field(min_length=2, max_length=5)


class PerformanceReport(BaseModel):
    source: str
    rows: list[ChannelMetrics]
    total: ChannelMetrics
    summary: str
    insights: list[str]
    recommendations: list[str]

    def digest(self) -> str:
        t = self.total
        parts = [f"{len(self.rows)} channel(s)", f"CTR {_pct(t.ctr)}", f"CVR {_pct(t.cvr)}"]
        parts += [f"CPA {_money(t.cpa)}", f"ROAS {_x(t.roas)}"]
        return "Performance: " + ", ".join(parts)

    def to_markdown(self) -> str:
        def row(m: ChannelMetrics) -> str:
            return (
                f"| {cell(m.name)} | {_count(m.impressions)} | {_count(m.clicks)} | "
                f"{_count(m.conversions)} | "
                f"{_money(m.spend)} | {_pct(m.ctr)} | {_pct(m.cvr)} | {_money(m.cpc)} | "
                f"{_money(m.cpa)} | {_x(m.roas)} |"
            )

        table = "\n".join(row(m) for m in [*self.rows, self.total])
        insights = "\n".join(f"- {i}" for i in self.insights)
        actions = "\n".join(f"- {r}" for r in self.recommendations)
        return (
            f"Source: {self.source}. Metrics are computed by code from your data.\n\n"
            "| Channel | Impressions | Clicks | Conversions | Spend | CTR | CVR | CPC | CPA "
            "| ROAS |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
            f"{table}\n\n{self.summary}\n\n**Insights:**\n{insights}\n\n"
            f"**Recommendations:**\n{actions}"
        )


def _count(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:,}" if float(value).is_integer() else f"{value:,.2f}".rstrip("0").rstrip(".")


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2%}"


def _money(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.2f}"


def _x(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}x"


class CroRecommendation(BaseModel):
    change: Text
    reason: Text
    impact: Literal["high", "medium", "low"]


class CroRecommendations(BaseModel):
    recommendations: list[CroRecommendation] = Field(min_length=2, max_length=6)


class CroAdvice(BaseModel):
    checks: list[ChecklistItem]
    score: float = Field(ge=0.0, le=1.0)
    recommendations: list[CroRecommendation]

    @model_validator(mode="after")
    def _order(self) -> CroAdvice:
        rank = {"high": 0, "medium": 1, "low": 2}
        self.recommendations.sort(key=lambda r: rank[r.impact])
        return self

    def digest(self) -> str:
        return f"CRO checklist {self.score:.0%}; failed: {failed_checks(self.checks)}"

    def to_markdown(self) -> str:
        checks = checklist_markdown(self.checks)
        recs = "\n".join(f"- **{r.impact}:** {r.change} ({r.reason})" for r in self.recommendations)
        return f"**Checklist ({self.score:.0%}):**\n{checks}\n\n**Recommendations:**\n{recs}"
