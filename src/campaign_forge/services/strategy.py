"""What a campaign's runs found out: audience, market, competitors and positioning.

Research stays in the records of the runs, so this reads it from there and keeps nothing. A
record also holds what its run took over from earlier ones (ADR-051), so the newest one is
usually enough. The marketing plan is a text of the campaign, with versions, and comes from there.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import get_args

from ..agents.schemas import (
    AUDIENCE_KIND,
    COMPETITORS_KIND,
    MARKET_KIND,
    PLAN_KIND,
    POSITIONING_KIND,
)
from ..domain.artifacts import Artifact
from ..domain.campaign import CampaignRun, Setting
from ..domain.scope import Scope
from ..exceptions import RunStoreError
from ..exports import is_simulated
from ..orchestration.state import RunRecord, RunStatus, StepStatus
from ..orchestration.templates import get_template
from ..storage import CampaignStore
from .brands import digests_of
from .campaigns import CampaignService, CampaignView, Content
from .findings import Findings, findings, title_of, verdicts
from .reuse import outdated_by, what_is_behind_steps
from .run_views import Origin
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
    #: The run that found it out.
    made_by: Origin
    #: The run of :class:`StrategySource` took it over from ``made_by``.
    taken_over: bool


@dataclass(frozen=True)
class StrategySource:
    """The newest run whose record has findings, its own or taken over."""

    run_id: str
    started_at: datetime
    simulated: bool
    #: What has changed since that one of the findings depends on.
    outdated_by: tuple[Setting, ...]
    #: False: there is a newer run, but it has no research, or not yet.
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
    def __init__(self, campaigns: CampaignService, runs: RunService, store: CampaignStore) -> None:
        self._campaigns = campaigns
        self._runs = runs
        self._store = store

    def read(self, scope: Scope, campaign_id: str) -> Strategy:
        """The newest findings of the campaign.

        Raises:
            NotFoundError: if the campaign is unknown in this scope.
        """
        view = self._campaigns.view(scope, campaign_id)
        plan = next((c for c in view.content if c.item.kind == PLAN_KIND), None)
        # A run for one text finds nothing out, and is no newer research (ADR-061).
        runs = self._store.runs(scope, campaign_id, one_text=False)
        started = {run.run_id: run.started_at for run in runs}
        lost = 0
        for run in runs[:_MAX_RUNS]:
            record, gone = self._record(scope, run)
            lost += gone
            if record is None:
                continue
            parts = _parts(record, started)
            if parts:
                source = StrategySource(
                    run_id=run.run_id,
                    started_at=run.started_at,
                    simulated=is_simulated(record),
                    outdated_by=self._outdated_by(scope, view, run, parts),
                    newest=run is runs[0],
                )
                return Strategy(source, parts, lost, True, plan)
        return Strategy(None, (), lost, bool(runs), plan)

    def _outdated_by(
        self, scope: Scope, view: CampaignView, run: CampaignRun, parts: tuple[StrategyPart, ...]
    ) -> tuple[Setting, ...]:
        """What has changed that one of the parts depends on, as for a text."""
        campaign, brands = view.campaign, digests_of(view.brand)
        briefs = self._store.briefs(scope, campaign.id)
        registry = self._runs.engine.registry
        behind = what_is_behind_steps(get_template(campaign.workflow), registry)
        changed = {
            setting
            for part in parts
            for setting in outdated_by(
                campaign, (run.brief_digest,), brands, behind.get(part.step_id), briefs
            )
        }
        return tuple(setting for setting in get_args(Setting) if setting in changed)

    def _record(self, scope: Scope, run: CampaignRun) -> tuple[RunRecord | None, bool]:
        """The record of a run, and whether there was one that is gone."""
        try:
            record = self._runs.record(run.run_id, scope=scope)
        except RunStoreError:
            return None, True
        if record is None:
            never_started = run.settled and run.status == RunStatus.FAILED.value
            starting = self._runs.is_running(run.run_id, scope=scope)
            starting = starting or self._runs.runs_elsewhere(run.run_id)
            return None, not never_started and not starting
        return record, False


def _parts(record: RunRecord, started: Mapping[str, datetime]) -> tuple[StrategyPart, ...]:
    found: dict[str, StrategyPart] = {}
    checked = verdicts(record.artifacts.values())
    for state in record.steps.values():
        artifact = record.artifacts.get(state.artifact_id or "")
        if artifact is None or state.status is not StepStatus.SUCCEEDED:
            continue
        if artifact.kind in STRATEGY_KINDS:
            maker = state.reused_from or record.run_id
            found[artifact.kind] = StrategyPart(
                step_id=state.step_id,
                title=title_of(artifact.kind),
                artifact=artifact,
                findings=findings(artifact, checked),
                edited=artifact.produced_by.agent_id == "human",
                made_by=Origin(maker, started.get(maker)),
                taken_over=state.reused_from is not None,
            )
    return tuple(found[kind] for kind in STRATEGY_KINDS if kind in found)
