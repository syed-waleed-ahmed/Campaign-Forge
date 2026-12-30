"""Results that a service is asked for, such as Google Analytics (ADR-074)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from ...domain.performance import Limit, PerformanceImport, Source
from ...domain.scope import Scope
from ...services import Platform
from ...services.links import typed_link_name
from ...services.results_ga4 import VisitsPreview
from ...services.results_sources import Asked, SourcePreview
from ..models import ErrorResponse
from .results import (
    ResultMetricsInfo,
    ResultsInfo,
    TextResultInfo,
    metrics_info,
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
    problem: str | None = Field(description="Why it cannot be asked, although it is set up.")


class SourceQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_day: date
    last_day: date = Field(
        description="At most two years after the first. What a service says about today and "
        "yesterday can still grow."
    )
    link_names: list[LinkName] = Field(
        default=[],
        max_length=10,
        description="`utm_campaign` in the links of this campaign. A name is asked for as links "
        "have it: `Spring Launch!` is `spring-launch`. Empty: the name of the campaign now, and "
        "what the last import from this service asked for.",
    )

    def asked(self) -> Asked:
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


class SourcePreviewInfo(BaseModel):
    """What a service says, and what saving it would change. Nothing is saved."""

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
        description="If this server has API keys. Everyone who uses it reads the same property, "
        "so visits through links of somebody else with the same campaign name are in the numbers "
        "too, and cannot be told apart."
    )
    fingerprint: str = Field(description="Send it back to save exactly these numbers.")


def _info(preview: SourcePreview) -> SourcePreviewInfo:
    assert isinstance(preview, VisitsPreview)
    found = preview.found
    return SourcePreviewInfo(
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
    ) -> SourcePreviewInfo:
        """Ask a service what the tagged links of this campaign did. Saves nothing.

        429 if this key, or the whole server, asked it too often within an hour.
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
        """Save the numbers of a preview, asked for with the same days and names.

        409 if the service has other numbers by now, or if they are saved already. An answer is
        held for 15 minutes at most; after that the service is asked again, which counts like a
        preview. For a day that an earlier import from this service has too, only the newer rows
        count.
        """
        sources.save(scope, campaign_id, source, body.asked(), body.fingerprint)
        return results_info(platform.results.view(scope, campaign_id))
