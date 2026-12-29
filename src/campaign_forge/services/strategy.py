"""What a campaign's runs found out: audience, market, competitors and positioning.

Research stays in the record of the run that did it, so this reads it from there and keeps
nothing. The marketing plan is a text of the campaign, with versions, and comes from there.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..agents.schemas import (
    AUDIENCE_KIND,
    COMPETITORS_KIND,
    MARKET_KIND,
    PLAN_KIND,
    POSITIONING_KIND,
)
from ..domain.artifacts import Artifact
from ..domain.campaign import CampaignRun
from ..domain.scope import Scope
from ..exceptions import RunStoreError
from ..exports import is_simulated
from ..orchestration.state import RunRecord, RunStatus, StepStatus
from ..storage.run_links import RunLinks
from .campaigns import CampaignService, Content
from .findings import Findings, findings, title_of, verdicts
from .runs import RunService

#: In the order a reader needs them.
STRATEGY_KINDS = (AUDIENCE_KIND, MARKET_KIND, COMPETITORS_KIND, POSITIONING_KIND)
#: How many runs to look back. Each one is a record to read.
_MAX_RUNS = 10


@dataclass(frozen=True)
class StrategyPart:
    step_id: str
    title: str
    artifact: Artifact
    findings: Findings
    #: A person changed it before approving it.
    edited: bool


@dataclass(frozen=True)
class StrategySource:
    """The run that the parts come from."""

    run_id: str
    finished_at: datetime
    simulated: bool
    #: The brief has changed since that run.
    outdated: bool
    #: There is a newer run, but it has no research, or not yet.
    newest: bool


@dataclass(frozen=True)
class Strategy:
    source: StrategySource | None
    parts: tuple[StrategyPart, ...]
    #: Runs that were newer than ``source`` (or all of them), but whose record is gone or
    #: cannot be read. Their research went with it.
    lost: int
    #: Whether the campaign has a run at all.
    has_run: bool
    plan: Content | None


class StrategyService:
    def __init__(self, campaigns: CampaignService, runs: RunService, links: RunLinks) -> None:
        self._campaigns = campaigns
        self._runs = runs
        self._links = links

    def read(self, scope: Scope, campaign_id: str) -> Strategy:
        """The newest findings of the campaign.

        Raises:
            NotFoundError: if the campaign is unknown in this scope.
        """
        view = self._campaigns.view(scope, campaign_id)
        plan = next((c for c in view.content if c.item.kind == PLAN_KIND), None)
        runs = self._links.runs(scope, campaign_id, limit=_MAX_RUNS)
        lost = 0
        for position, run in enumerate(runs):
            record, lost_now = self._record(scope, run)
            lost += lost_now
            if record is None:
                continue
            parts = _parts(record)
            if parts:
                source = StrategySource(
                    run_id=run.run_id,
                    finished_at=max(part.artifact.created_at for part in parts),
                    simulated=is_simulated(record),
                    outdated=run.brief_digest != view.campaign.brief.digest(),
                    newest=position == 0,
                )
                return Strategy(source, parts, lost, True, plan)
        return Strategy(None, (), lost, bool(runs), plan)

    def _record(self, scope: Scope, run: CampaignRun) -> tuple[RunRecord | None, bool]:
        """The record of a run, and whether there was one that is gone."""
        try:
            record = self._runs.record(run.run_id, scope=scope)
        except RunStoreError:
            return None, True
        if record is None:
            never_started = run.settled and run.status == RunStatus.FAILED.value
            return None, not never_started and not self._runs.is_running(run.run_id, scope=scope)
        return record, False


def _parts(record: RunRecord) -> tuple[StrategyPart, ...]:
    found: dict[str, StrategyPart] = {}
    checked = verdicts(record.artifacts.values())
    for state in record.steps.values():
        artifact = record.artifacts.get(state.artifact_id or "")
        if artifact is None or state.status is not StepStatus.SUCCEEDED:
            continue
        if artifact.kind in STRATEGY_KINDS:
            found[artifact.kind] = StrategyPart(
                step_id=state.step_id,
                title=title_of(artifact.kind),
                artifact=artifact,
                findings=findings(artifact, checked),
                edited=artifact.produced_by.agent_id == "human",
            )
    return tuple(found[kind] for kind in STRATEGY_KINDS if kind in found)
