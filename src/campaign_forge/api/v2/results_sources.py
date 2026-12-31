"""Results that a service is asked for: the visits of Google Analytics (ADR-074), and the totals
of posts in Buffer and emails in Brevo (ADR-075)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from ...domain.performance import Limit, Metric, PerformanceImport, Source
from ...domain.scope import Scope
from ...services import Platform
from ...services.links import typed_link_name
from ...services.post_numbers import Reason
from ...services.results_ga4 import VisitsPreview
from ...services.results_posts import SentPart, TotalsPreview
from ...services.results_sources import Asked, SourcePreview
from ..models import ErrorResponse
from .results import (
    OverlapInfo,
    ResultMetricsInfo,
    ResultsInfo,
    TextResultInfo,
    metrics_info,
    overlap_infos,
    results_info,
    text_info,
)

_NO_ANSWER: dict[int | str, dict[str, Any]] = {
    502: {
        "model": ErrorResponse,
        "description": "`source_failed`: the service gave no answer, and why. Nothing was saved",
    }
}
LinkName = Annotated[
    str, StringConstraints(min_length=1, max_length=200), AfterValidator(typed_link_name)
]


class ResultSourceInfo(BaseModel):
    id: Source
    name: str
    counts: Literal["visits", "totals"] = Field(
        description="`visits`: the visits of a website, for the days that you ask for. `totals`: "
        "the total of each post or email that was sent there, without days."
    )
    problem: str | None = Field(description="Why it cannot be asked, although it is set up.")


class SourceQuestion(BaseModel):
    """What a service that counts visits needs. For any other it is `{}`: this server knows which
    posts and emails it sent there."""

    model_config = ConfigDict(extra="forbid")

    first_day: date | None = None
    last_day: date | None = Field(
        default=None,
        description="At most two years after the first. What a service says about today and "
        "yesterday can still grow.",
    )
    link_names: list[LinkName] = Field(
        default=[],
        max_length=10,
        description="`utm_campaign` in the links of this campaign. A name is asked for as links "
        "have it: `Spring Launch!` is `spring-launch`. Empty: the name of the campaign now, and "
        "what the last import from this service asked for.",
    )

    @model_validator(mode="after")
    def _all_or_nothing(self) -> SourceQuestion:
        days = (self.first_day, self.last_day)
        if None in days and (any(days) or self.link_names):
            raise ValueError("a question about visits needs `first_day` and `last_day`")
        return self

    def asked(self) -> Asked | None:
        if self.first_day is None or self.last_day is None:
            return None
        return Asked(self.first_day, self.last_day, tuple(self.link_names))


class SourceImport(SourceQuestion):
    fingerprint: str = Field(max_length=100, description="Of the preview that you accept.")


class LeftOutInfo(BaseModel):
    reason: Literal["unknown_text", "no_text", "other_campaign"] = Field(
        description="`unknown_text`: the link names a text that this campaign does not have. "
        "`no_text`: it names the campaign and no text. `other_campaign`: it has a tag of this "
        "program and names another campaign."
    )
    visits: int
    names: list[str] = Field(description="What the links name instead. At most 10.")


class VisitsPreviewInfo(BaseModel):
    """The visits that a service counted, and what saving them would change. Nothing is saved."""

    counts: Literal["visits"]
    first_day: date
    last_day: date
    time_zone: str = Field(description="Where a day begins at the service. Empty: it did not say.")
    link_names: list[str] = Field(description="The names in links that it was asked for.")
    rows: int
    channels: list[ResultMetricsInfo]
    total: ResultMetricsInfo | None
    texts: list[TextResultInfo]
    left_out: list[LeftOutInfo] = Field(description="Visits that are not in the rows, and why.")
    limits: list[Limit] = Field(description="What limits the trust in the numbers.")
    replaced: int = Field(description="Rows of earlier imports that would not count any more.")
    same_as: PerformanceImport | None = Field(
        description="The import that has the same answer, if no newer one is about its days."
    )
    namesakes: list[str] = Field(
        description="Other campaigns of yours with the same name in their links. Their visits "
        "cannot be told apart from those of this one."
    )
    shared: bool = Field(
        description="If others than you and your team can use this server. All of them read the "
        "same property, so visits through links of somebody else with the same campaign name are "
        "in the numbers too, and cannot be told apart."
    )
    fingerprint: str = Field(description="Send it back to save exactly these numbers.")


class SentInfo(BaseModel):
    """A post or an email that was sent to the service."""

    tag: str = Field(description="Its `utm_content`, such as `social-2-v1`.")
    content_id: str
    version: int
    number: int = Field(description="Its place in the text, from 1.")
    kind: Literal["ad", "post", "email"]
    label: str
    channel: str = Field(description="Where it went: the network of a post, or `Email`.")
    account: str = Field(
        description="The account in Buffer or the sender in Brevo, as it was called at that time."
    )


class CountedInfo(SentInfo):
    """One row: the total since it went out, as the service has it now."""

    day: date = Field(description="The day it went out, in UTC.")
    impressions: int | None
    clicks: int | None


class NotCountedInfo(SentInfo):
    reason: Reason = Field(
        description="`not_out`: it is a draft, or it waits. `no_date`: it went out, or it is in "
        "the archive of the service, which does not say when it went out. `reminder`: Buffer "
        "reminded a person to publish it, and does not know if that was done. `not_counted`: it "
        "is out, and the service has not counted anything yet. `no_numbers`: nobody reports "
        "impressions or clicks above 0. `gone`: the service does not have it any more. "
        "`hidden`: Buffer does not show it to the key. `account_gone`: its account is not in "
        "Buffer any more. `unknown`: it may be there, but no answer said so when it was sent."
    )
    state: str = Field(description="Only for `not_out` and `no_date`: what the service calls that.")
    stays: bool = Field(
        description="A number of this text in this channel was saved before, and stays."
    )


class DroppedInfo(BaseModel):
    """A saved number without a newer one."""

    tag: str
    label: str
    channel: str
    day: date


class TotalsPreviewInfo(BaseModel):
    """What a service says about the posts or emails of this campaign, and what saving it would
    change. Nothing is saved. The newest are first."""

    counts: Literal["totals"]
    rows: int
    counted: list[CountedInfo]
    left_out: list[NotCountedInfo] = Field(description="Without a row, and why. Never a 0.")
    more: int = Field(
        description="How many older ones the service was not asked about. An answer is about the "
        "newest 60 posts or 20 emails."
    )
    replaced: int = Field(description="Rows of earlier answers that would not count any more.")
    same_as: PerformanceImport | None = Field(
        description="The import that has the same rows, if all of them count."
    )
    dropped: list[DroppedInfo] = Field(
        description="Saved numbers that would go, although nothing newer is known about their "
        "posts: another post of the same text in the same channel takes the place of all of them."
    )
    overlaps: list[OverlapInfo] = Field(
        description="Where a file has numbers that can be about the same posts. Both would count."
    )
    file_channels: list[str] = Field(
        description="The channels of files with impressions or clicks. The same posts can be "
        "there under another name."
    )
    incomplete: list[Metric] = Field(
        description="Totals of the campaign that would be empty, because the service does not "
        "report these numbers."
    )
    fingerprint: str = Field(description="Send it back to save exactly these numbers.")


SourcePreviewInfo = Annotated[VisitsPreviewInfo | TotalsPreviewInfo, Field(discriminator="counts")]


def _info(preview: SourcePreview) -> VisitsPreviewInfo | TotalsPreviewInfo:
    if isinstance(preview, TotalsPreview):
        return _totals_info(preview)
    assert isinstance(preview, VisitsPreview)  # there is no other one
    return _visits_info(preview)


def _totals_info(preview: TotalsPreview) -> TotalsPreviewInfo:
    found = preview.found
    return TotalsPreviewInfo(
        counts="totals",
        rows=len(found.counted),
        counted=[
            CountedInfo(
                **_sent(part, said.channel),
                day=said.day,
                impressions=said.impressions,
                clicks=said.clicks,
            )
            for part, said in found.counted
        ],
        left_out=[
            NotCountedInfo(
                **_sent(part, said.channel),
                reason=said.reason,
                state=said.state,
                stays=preview.stays(part),
            )
            for part, said in found.left_out
        ],
        more=found.more,
        replaced=preview.replaced,
        same_as=preview.same,
        dropped=[
            DroppedInfo(tag=one.tag, label=one.text.part.label, channel=one.channel, day=one.day)
            for one in preview.dropped
        ],
        overlaps=overlap_infos(preview.overlaps),
        file_channels=list(preview.file_channels),
        incomplete=list(preview.incomplete),
        fingerprint=preview.fingerprint,
    )


def _sent(part: SentPart, channel: str) -> dict[str, Any]:
    """What :class:`SentInfo` needs."""
    text = part.text
    return {
        "tag": part.tag,
        "content_id": text.item.id,
        "version": text.version,
        "number": text.part.number,
        "kind": text.part.kind,
        "label": text.part.label,
        "channel": channel,
        "account": part.account,
    }


def _visits_info(preview: VisitsPreview) -> VisitsPreviewInfo:
    found = preview.found
    return VisitsPreviewInfo(
        counts="visits",
        first_day=found.asked.first,
        last_day=found.asked.last,
        time_zone=found.time_zone,
        link_names=list(found.asked.link_names),
        rows=len(found.rows),
        channels=[metrics_info(row) for row in preview.channels],
        total=metrics_info(preview.total) if preview.total else None,
        texts=[text_info(text) for text in preview.texts],
        left_out=[
            LeftOutInfo(reason=group.reason, visits=group.visits, names=list(group.names))
            for group in found.left_out
        ],
        limits=list(found.limits),
        replaced=preview.replaced,
        same_as=preview.same,
        namesakes=list(preview.namesakes),
        shared=preview.shared,
        fingerprint=preview.fingerprint,
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    sources = platform.result_sources
    path = "/campaigns/{campaign_id}/results/sources/{source}"

    @router.get("/results/sources", response_model=list[ResultSourceInfo], tags=["results"])
    def list_sources(scope: Scope = Depends(caller)) -> list[ResultSourceInfo]:
        """The services that this server can ask for results. Empty: none is set up."""
        return [
            ResultSourceInfo.model_validate(state, from_attributes=True)
            for state in sources.states()
        ]

    @router.post(
        f"{path}/preview",
        response_model=SourcePreviewInfo,
        responses=_NO_ANSWER,
        tags=["results"],
    )
    def preview_answer(
        campaign_id: str, source: str, body: SourceQuestion, scope: Scope = Depends(caller)
    ) -> VisitsPreviewInfo | TotalsPreviewInfo:
        """Ask a service for the results of this campaign. Saves nothing.

        429 if the service got too many requests from this key or team, or from the whole server.
        """
        return _info(sources.look(scope, campaign_id, source, body.asked()))

    @router.post(
        f"{path}/imports",
        response_model=ResultsInfo,
        status_code=status.HTTP_201_CREATED,
        responses=_NO_ANSWER,
        tags=["results"],
    )
    def add_answer(
        campaign_id: str, source: str, body: SourceImport, scope: Scope = Depends(caller)
    ) -> ResultsInfo:
        """Save the numbers of a preview, asked for in the same way.

        409 if the service has other numbers by now, or if they are saved already. An answer is
        held for 15 minutes at most; after that the service is asked again, which counts like a
        preview. The newest answer of a service counts: of visits for a day, and of totals for a
        text in a channel.
        """
        sources.save(scope, campaign_id, source, body.asked(), body.fingerprint)
        return results_info(platform.results.view(scope, campaign_id))
