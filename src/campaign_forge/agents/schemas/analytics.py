"""Contracts of the analytics agents: experiments, performance and conversion advice."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from statistics import NormalDist
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from ...domain.provenance import Basis, Claim
from ...domain.tables import decimal_mark, parse_number, parse_whole_number, read_table
from ..fields import (
    ByCode,
    ChecklistItem,
    Long,
    Short,
    Text,
    cell,
    checklist_markdown,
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
    two-proportion z-test, alpha 0.05, power 0.8)."""
    p1 = baseline
    p2 = min(p1 * (1 + relative_lift), 0.999)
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


def _ratio(numerator: float, denominator: float) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


class ChannelMetrics(BaseModel):
    name: str
    impressions: int = Field(ge=0)
    clicks: int = Field(ge=0)
    #: Attribution models report fractions of a conversion.
    conversions: int | float = Field(ge=0)
    spend: float = Field(ge=0)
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
        self.roas = _ratio(self.revenue, self.spend) if self.revenue is not None else None
        return self


_COLUMNS = {
    "name": ("channel", "campaign", "name", "source"),
    "impressions": ("impressions", "impr"),
    "clicks": ("clicks",),
    "conversions": ("conversions", "purchases", "leads", "signups"),
    "spend": ("spend", "cost", "amount spent"),
    "revenue": ("revenue", "sales", "conversion value"),
}
#: The row that exports add below the data. Counting it would double every total.
_TOTAL_ROW_RE = re.compile(r"(?:grand )?totals?(?:\s*[:(].*)?", re.IGNORECASE)
#: "Total - all campaigns" is such a row too, but "Total-Energies" is a name.
_MAYBE_TOTAL_RE = re.compile(r"(?:grand )?totals?\s*-.*", re.IGNORECASE)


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
    separator, table = read_table(text)
    if not table:
        raise ValueError("performance CSV has no data rows")
    headers = {name.casefold(): index for index, name in reversed([*enumerate(table[0])])}
    columns = {
        field: next(headers[a] for a in aliases if a in headers)
        for field, aliases in _COLUMNS.items()
        if any(a in headers for a in aliases)
    }
    missing = [f for f in _COLUMNS if f not in columns and f != "revenue"]
    if missing:
        raise ValueError(f"performance CSV is missing column(s): {', '.join(missing)}")
    records = [
        {field: row[index] if index < len(row) else "" for field, index in columns.items()}
        for row in table[1:]
    ]
    whole = [r[field] for r in records for field in ("impressions", "clicks")]
    amounts = [r[field] for r in records for field in columns if field != "name"]
    fields = {index: field for field, index in columns.items() if field != "name"}
    whole += [cell for index, cell in notation if fields.get(index) in ("impressions", "clicks")]
    amounts += [cell for index, cell in notation if index in fields]
    try:
        mark = decimal_mark(amounts, whole, separator)
    except ValueError as exc:
        raise ValueError(f"performance CSV: {exc}") from exc
    rows = []
    for number, record in enumerate(records, start=2):
        try:
            rows.append(_metrics(record, mark, number))
        except ValueError as exc:
            raise ValueError(f"performance CSV row {number} is not valid: {exc}") from exc
    if not rows:
        raise ValueError("performance CSV has no data rows")
    return _without_totals(rows) or rows


def _without_totals(rows: list[ChannelMetrics]) -> list[ChannelMetrics]:
    rows = [r for r in rows if not _TOTAL_ROW_RE.fullmatch(r.name)]
    named = [r for r in rows if not _MAYBE_TOTAL_RE.fullmatch(r.name)]
    sums = (sum(r.impressions for r in named), sum(r.clicks for r in named))
    return [
        r
        for r in rows
        if not (_MAYBE_TOTAL_RE.fullmatch(r.name) and (r.impressions, r.clicks) == sums)
    ]


def _metrics(record: dict[str, str], mark: str, number: int) -> ChannelMetrics:
    def read(field: str, parse: Callable[[str, str], float]) -> float:
        try:
            return parse(record[field], mark)
        except ValueError as exc:
            raise ValueError(f"{field}: {exc}") from exc

    conversions = read("conversions", parse_number)
    return ChannelMetrics(
        name=record["name"] or f"row {number}",
        impressions=int(read("impressions", parse_whole_number)),
        clicks=int(read("clicks", parse_whole_number)),
        conversions=int(conversions) if conversions.is_integer() else conversions,
        spend=read("spend", parse_number),
        revenue=read("revenue", parse_number) if record.get("revenue") else None,
    )


def _tidy(value: float) -> int | float:
    """``value`` without the noise of adding fractions: 19.5, and 19 instead of 19.0."""
    rounded = float(f"{value:.12g}")
    return int(rounded) if rounded.is_integer() else rounded


def totals(rows: list[ChannelMetrics]) -> ChannelMetrics:
    has_revenue = all(r.revenue is not None for r in rows)
    return ChannelMetrics(
        name="Total",
        impressions=sum(r.impressions for r in rows),
        clicks=sum(r.clicks for r in rows),
        conversions=_tidy(sum(r.conversions for r in rows)),
        spend=round(sum(r.spend for r in rows), 2),
        revenue=round(sum(r.revenue or 0 for r in rows), 2) if has_revenue else None,
    )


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
                f"| {cell(m.name)} | {m.impressions:,} | {m.clicks:,} | {_count(m.conversions)} | "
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


def _count(value: float) -> str:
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
