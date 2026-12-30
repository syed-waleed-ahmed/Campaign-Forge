"""``/api/v2/campaigns/{campaign_id}/strategy``: what the campaign's runs found out."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ...domain.campaign import Setting
from ...domain.scope import Scope
from ...exports import markdown_to_html
from ...services import Platform
from ...services.findings import readable
from ...services.strategy import Strategy, StrategyPart
from .runs import EarlierRunInfo, FindingsInfo, findings_info


class StrategyPartInfo(FindingsInfo):
    step_id: str
    kind: str
    title: str
    edited: bool = Field(description="A person changed it before approving it.")
    made_by: EarlierRunInfo = Field(description="The run that found it out.")
    taken_over: bool = Field(description="`run` took it over from `made_by`.")
    html: str


class StrategyRun(BaseModel):
    """The newest run that has findings, its own or taken over."""

    id: str
    started_at: datetime
    simulated: bool
    outdated: bool = Field(description="Something has changed that the findings depend on.")
    outdated_by: list[Setting] = Field(description="What has changed.")
    newest: bool = Field(description="False: a later run has no findings, or not yet.")


class StrategyPlan(BaseModel):
    """The marketing plan: a text of the campaign, so it is edited there."""

    id: str
    version: int
    outdated: bool
    outdated_by: list[Setting]
    updated_at: datetime
    html: str


class StrategyInfo(BaseModel):
    run: StrategyRun | None
    parts: list[StrategyPartInfo]
    lost: int = Field(description="Later runs whose record is deleted or cannot be read.")
    has_run: bool
    plan: StrategyPlan | None


def _part(part: StrategyPart) -> StrategyPartInfo:
    return StrategyPartInfo.model_validate(
        {
            "step_id": part.step_id,
            "kind": part.artifact.kind,
            "title": part.title,
            "edited": part.edited,
            "made_by": {"id": part.made_by.run_id, "started_at": part.made_by.started_at},
            "taken_over": part.taken_over,
            "html": markdown_to_html(readable(part.artifact)),
            **findings_info(part.findings),
        }
    )


def _strategy(found: Strategy) -> StrategyInfo:
    source, plan = found.source, found.plan
    return StrategyInfo(
        run=source
        and StrategyRun(
            id=source.run_id,
            started_at=source.started_at,
            simulated=source.simulated,
            outdated=bool(source.outdated_by),
            outdated_by=list(source.outdated_by),
            newest=source.newest,
        ),
        parts=[_part(part) for part in found.parts],
        lost=found.lost,
        has_run=found.has_run,
        plan=plan
        and StrategyPlan(
            id=plan.item.id,
            version=plan.version.number,
            outdated=plan.outdated,
            outdated_by=list(plan.outdated_by),
            updated_at=plan.version.created_at,
            html=markdown_to_html(readable(plan.version.artifact)),
        ),
    )


def add_strategy_routes(
    router: APIRouter, platform: Platform, caller: Callable[..., Scope]
) -> None:
    @router.get(
        "/campaigns/{campaign_id}/strategy", response_model=StrategyInfo, tags=["campaigns"]
    )
    def get_strategy(campaign_id: str, scope: Scope = Depends(caller)) -> StrategyInfo:
        """Audience, market, competitors and positioning from the newest run that has them.

        They are read from the record of the run, which also holds what it took over from earlier
        ones. The claims of each part come with their basis and sources. The marketing plan is
        the newest version of that text.
        """
        return _strategy(platform.strategy.read(scope, campaign_id))
