"""The endpoints of a campaign's results: imports, targets and comparisons (ADR-056)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from ...domain.performance import Limit, Measure, Metric, PerformanceImport, Source
from ...domain.scope import Scope
from ...services import Platform
from ...services.results import (
    CampaignMetrics,
    Preview,
    Rate,
    Results,
    Side,
    TextComparison,
    TextResult,
)
from ...services.results_overlaps import Overlap

#: How many skipped rows are listed. The rest is counted.
MAX_LISTED_ROWS = 50
_FILE = Body(
    default=b"",
    media_type="text/csv",
    description="The file as it is: CSV with a row for each day and channel.",
)
_NAME = Query(default="", max_length=500, description="What the file is called.")
_DAY_FIRST = Query(
    default=None,
    description="How to read a date like 01/02/2026: true for 1 February. Needed only when "
    "the answer is 422 `ambiguous_dates`.",
)


class TargetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float = Field(
        gt=0,
        le=1e12,
        allow_inf_nan=False,
        description="For `ctr` and `cvr` a share: 0.025 is 2.5%.",
    )


class MetricsInfo(BaseModel):
    """Counts and what code computes from them. Empty: not measured, or a division by 0."""

    name: str
    impressions: int | None
    clicks: int | None
    conversions: float | None
    spend: float | None = Field(description="In the currency of the file.")
    revenue: float | None
    ctr: float | None = Field(description="Clicks for each impression.")
    cvr: float | None = Field(description="Conversions for each click.")
    cpc: float | None = Field(description="Spend for each click.")
    cpa: float | None = Field(description="Spend for each conversion.")
    roas: float | None = Field(description="Revenue for each unit of spend.")


class ResultMetricsInfo(MetricsInfo):
    """The same, and beside it what web analytics counted on the website.

    `clicks` and `visits` count the same people in two ways, so nothing adds them up.
    """

    visits: int | None = Field(description="Sessions that a link of the campaign started.")
    key_events: float | None
    key_events_per_visit: float | None = Field(
        description="Not a rate: one visit can have several key events."
    )


class DayInfo(ResultMetricsInfo):
    channels: int = Field(
        description="How many channels report something about themselves for this day. With "
        "fewer than on other days, their numbers can be lower for that reason alone."
    )


class ColumnInfo(BaseModel):
    field: Literal["day", "channel", "tag"] | Measure
    header: str = Field(description="The heading in the file.")


class SkippedInfo(BaseModel):
    line: int = Field(description="The line in the file; the header is line 1.")
    reason: str


class OverlapInfo(BaseModel):
    """A channel with impressions or clicks from a file and from a service.

    Both count. Only a person knows if they are about the same posts, or if the file has other
    ones, such as ads.
    """

    source: Source
    service: str = Field(description="The name of the service.")
    channel: str = Field(description="What the service calls the channel.")
    in_file: str = Field(description="What the file calls it. Another name: one text is in both.")
    tags: list[str] = Field(description="The texts that both name in this channel.")


class PreviewInfo(BaseModel):
    """What a file says, and what saving it would change. Nothing is saved."""

    columns: list[ColumnInfo]
    missing: list[Measure] = Field(description="Measures that the file does not have.")
    unused: list[str] = Field(description="Headings that mean nothing here.")
    rows: int
    first_day: date | None
    last_day: date | None
    channels: list[MetricsInfo]
    total: MetricsInfo | None
    skipped: int
    skipped_rows: list[SkippedInfo] = Field(description=f"At most {MAX_LISTED_ROWS}.")
    replaced: int = Field(
        description="Rows of earlier imports that would not count any more. They count again if "
        "you delete this one."
    )
    same_as: PerformanceImport | None = Field(
        description="The import that has the same rows, if all of them count."
    )
    overlaps: list[OverlapInfo] = Field(
        description="Where a service has numbers that can be about the same posts."
    )
    matched: int = Field(description="Rows that name a text of this campaign.")
    unknown_tags: list[str] = Field(description="Other names in that column.")


class TextResultInfo(BaseModel):
    """What one ad, post or email in one version did."""

    tag: str = Field(description="Its `utm_content`, such as `ads-2-v1`.")
    content_id: str
    version: int
    number: int = Field(description="Its place in the text, from 1.")
    kind: Literal["ad", "post", "email"]
    channel: str
    label: str
    metrics: ResultMetricsInfo


class TargetInfo(BaseModel):
    metric: Metric
    target: float
    at_most: bool = Field(description="The target is a ceiling.")
    measured: float | None = Field(description="Empty: not measured, or not complete.")
    state: Literal["met", "not_met", "no_data"]
    known: float | None = Field(
        description="Only for a count or an amount that is not complete: what is there of it, "
        "because some rows lack the number, or because a service says that there can be more "
        "visits or key events. It is a lower limit and not the total. It gives a state if it is "
        "over a ceiling, or if it reaches a goal."
    )
    missing: list[str] = Field(
        description="The channels of the rows without the number. Empty for visits and key events."
    )


class SampleSizeInfo(BaseModel):
    lift: float
    per_variant: int | None = Field(description="Empty: the rate cannot grow by so much.")


class TestPlanInfo(BaseModel):
    """How large a test has to be, from a rate that was measured."""

    name: str
    rate: Rate
    hits: float
    base: int
    sizes: list[SampleSizeInfo]


class SourceLimitsInfo(BaseModel):
    """What limits the trust in the numbers of one service that count now."""

    source: Source
    name: str
    limits: list[Limit]


class ResultsInfo(BaseModel):
    imports: list[PerformanceImport]
    limits: list[SourceLimitsInfo] = Field(
        description="Only of services. What was said of a day does not count any more after a "
        "newer answer about that day."
    )
    overlaps: list[OverlapInfo] = Field(
        description="Where a file and a service have numbers that can be about the same posts."
    )
    channels: list[ResultMetricsInfo]
    total: ResultMetricsInfo | None
    days: list[DayInfo]
    texts: list[TextResultInfo]
    unknown_tags: list[str] = Field(description="Names in the files that fit no text. At most 10.")
    unknown_rows: int
    targets: list[TargetInfo]
    tests: list[TestPlanInfo]


class SideInfo(BaseModel):
    text: TextResultInfo
    hits: float | None
    base: int | None
    share: float | None


class TextComparisonInfo(BaseModel):
    """Two texts by one rate. `needed` is the sample size of a test from the first one's rate.

    `not_enough` until both have so many: what leads early often does not stay ahead.
    """

    rate: Rate
    lift: float
    first: SideInfo
    second: SideInfo
    needed: int | None
    state: Literal["no_data", "not_enough", "no_difference", "first", "second"]
    p_value: float | None = Field(description="How often chance alone gives such a difference.")


def _preview_info(preview: Preview) -> PreviewInfo:
    return PreviewInfo(
        columns=[
            ColumnInfo.model_validate({"field": field, "header": header})
            for field, header in preview.columns.items()
        ],
        missing=list(preview.missing),
        unused=list(preview.unused),
        rows=preview.rows,
        first_day=preview.first_day,
        last_day=preview.last_day,
        channels=[MetricsInfo(**row.model_dump()) for row in preview.channels],
        total=MetricsInfo(**preview.total.model_dump()) if preview.total else None,
        skipped=len(preview.skipped),
        skipped_rows=[
            SkippedInfo(line=row.number, reason=row.reason)
            for row in preview.skipped[:MAX_LISTED_ROWS]
        ],
        replaced=preview.replaced,
        same_as=preview.same,
        overlaps=overlap_infos(preview.overlaps),
        matched=preview.matched,
        unknown_tags=list(preview.unknown_tags),
    )


def overlap_infos(overlaps: Iterable[Overlap]) -> list[OverlapInfo]:
    return [OverlapInfo.model_validate(one, from_attributes=True) for one in overlaps]


def metrics_info(row: CampaignMetrics) -> ResultMetricsInfo:
    return ResultMetricsInfo(**row.model_dump())


def text_info(result: TextResult) -> TextResultInfo:
    return TextResultInfo(
        tag=result.tag,
        content_id=result.item.id,
        version=result.version,
        number=result.part.number,
        kind=result.part.kind,
        channel=result.part.channel,
        label=result.part.label,
        metrics=metrics_info(result.metrics),
    )


def results_info(results: Results) -> ResultsInfo:
    return ResultsInfo(
        imports=list(results.imports),
        limits=[
            SourceLimitsInfo(source=group.source, name=group.name, limits=list(group.limits))
            for group in results.limits
        ],
        overlaps=overlap_infos(results.overlaps),
        channels=[metrics_info(row) for row in results.channels],
        total=metrics_info(results.total) if results.total else None,
        days=[DayInfo(**day.metrics.model_dump(), channels=day.channels) for day in results.days],
        texts=[text_info(text) for text in results.texts],
        unknown_tags=list(results.unknown_tags),
        unknown_rows=results.unknown_rows,
        targets=[
            TargetInfo(
                metric=t.metric,
                target=t.target,
                at_most=t.at_most,
                measured=t.measured,
                state=t.state,
                known=t.known,
                missing=list(t.missing),
            )
            for t in results.targets
        ],
        tests=[
            TestPlanInfo(
                name=plan.name,
                rate=plan.rate,
                hits=plan.hits,
                base=plan.base,
                sizes=[SampleSizeInfo(lift=s.lift, per_variant=s.per_variant) for s in plan.sizes],
            )
            for plan in results.tests
        ],
    )


def _side_info(side: Side) -> SideInfo:
    return SideInfo(text=text_info(side.text), hits=side.hits, base=side.base, share=side.share)


def _comparison_info(compared: TextComparison) -> TextComparisonInfo:
    return TextComparisonInfo(
        rate=compared.rate,
        lift=compared.lift,
        first=_side_info(compared.first),
        second=_side_info(compared.second),
        needed=compared.needed,
        state=compared.state,
        p_value=compared.p_value,
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    results = platform.results
    path = "/campaigns/{campaign_id}/results"

    @router.get(path, response_model=ResultsInfo, tags=["results"])
    def get_results(campaign_id: str, scope: Scope = Depends(caller)) -> ResultsInfo:
        """What was imported, by channel, by day and by text, with your targets.

        Only imported numbers and what follows from them. Nothing is estimated.
        """
        return results_info(results.view(scope, campaign_id))

    @router.post(f"{path}/preview", response_model=PreviewInfo, tags=["results"])
    def preview_import(
        campaign_id: str,
        data: bytes = _FILE,
        day_first: bool | None = _DAY_FIRST,
        scope: Scope = Depends(caller),
    ) -> PreviewInfo:
        """Read a file and say what was understood. Saves nothing."""
        return _preview_info(results.preview(scope, campaign_id, data, day_first=day_first))

    @router.post(
        f"{path}/imports",
        response_model=ResultsInfo,
        status_code=status.HTTP_201_CREATED,
        tags=["results"],
    )
    def add_import(
        campaign_id: str,
        data: bytes = _FILE,
        name: str = _NAME,
        day_first: bool | None = _DAY_FIRST,
        scope: Scope = Depends(caller),
    ) -> ResultsInfo:
        """Save the rows of a file.

        The same rows a second time are refused (409), as long as all of them count. For a day
        and a channel that an earlier import has too, only the newer rows count.
        """
        results.add(scope, campaign_id, data, name=name, day_first=day_first)
        return results_info(results.view(scope, campaign_id))

    @router.delete(f"{path}/imports/{{import_id}}", response_model=ResultsInfo, tags=["results"])
    def delete_import(
        campaign_id: str, import_id: str, scope: Scope = Depends(caller)
    ) -> ResultsInfo:
        """Delete an import and its rows. What it replaced counts again."""
        results.delete(scope, campaign_id, import_id)
        return results_info(results.view(scope, campaign_id))

    @router.put(f"{path}/targets/{{metric}}", response_model=ResultsInfo, tags=["results"])
    def set_target(
        campaign_id: str, metric: Metric, body: TargetRequest, scope: Scope = Depends(caller)
    ) -> ResultsInfo:
        """Set what you want to reach. For `spend`, `cpc` and `cpa` it is a ceiling."""
        results.set_target(scope, campaign_id, metric, body.value)
        return results_info(results.view(scope, campaign_id))

    @router.delete(f"{path}/targets/{{metric}}", response_model=ResultsInfo, tags=["results"])
    def delete_target(
        campaign_id: str, metric: Metric, scope: Scope = Depends(caller)
    ) -> ResultsInfo:
        results.set_target(scope, campaign_id, metric, None)
        return results_info(results.view(scope, campaign_id))

    @router.get(f"{path}/compare", response_model=TextComparisonInfo, tags=["results"])
    def compare_texts(
        campaign_id: str,
        first: str = Query(max_length=100, description="A `tag` of the results."),
        second: str = Query(max_length=100),
        rate: Rate = Query(default="click"),
        lift: float = Query(
            default=0.2,
            ge=0.05,
            le=2,
            description="The smallest difference that matters to you, relative to the first "
            "rate: 0.2 is 20%.",
        ),
        scope: Scope = Depends(caller),
    ) -> TextComparisonInfo:
        """Compare two texts, or two versions of one, once there is enough data."""
        return _comparison_info(
            results.compare(scope, campaign_id, first=first, second=second, rate=rate, lift=lift)
        )
