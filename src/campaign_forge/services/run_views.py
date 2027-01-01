"""Every run of a person for reading: also those of the command line and of ``/api/v1``.

There is no store of its own. The list comes from the summaries of the run store, a run from
its record, and the numbers of a step from the events in that record (ADR-063). What a run
is allowed to do next is decided by :class:`~campaign_forge.services.runs.RunService`; this
module only says which of it makes sense to offer.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from ..core.budget import BudgetLimits
from ..core.events import Event, EventType
from ..domain.artifacts import Artifact
from ..domain.scope import Scope
from ..domain.usage import TokenUsage
from ..exceptions import NotFoundError, RunNotFoundError
from ..exports import is_simulated
from ..orchestration.state import (
    MAX_EVENTS,
    RunRecord,
    RunStatus,
    RunSummary,
    StepState,
    StepStatus,
)
from ..storage.run_links import CampaignLink, RunLinks, TextLink
from .campaigns import INTERRUPTED, STARTING
from .findings import Findings, findings, title_of, verdicts
from .runs import RunService

#: Statuses that only a process that executes the run can leave.
_EXECUTING = frozenset({RunStatus.PENDING, RunStatus.PLANNING, RunStatus.RUNNING})
_RESUMABLE = frozenset({RunStatus.PAUSED.value, RunStatus.FAILED.value, INTERRUPTED})
_OVER = frozenset({RunStatus.COMPLETED.value, RunStatus.CANCELLED.value})


@dataclass(frozen=True)
class RunLine:
    """A line of the list of runs."""

    summary: RunSummary
    status: str
    campaign: CampaignLink | None

    def steps(self, status: StepStatus) -> int:
        """How many steps have this status."""
        return sum(found is status for found in self.summary.steps.values())


@dataclass(frozen=True)
class RunLines:
    """``total`` counts the runs with the wanted status; ``unreadable`` are in no list."""

    lines: list[RunLine]
    total: int
    unreadable: tuple[str, ...]
    next: tuple[str, str] | None


@dataclass(frozen=True)
class Call:
    """One model call, as far as the provider reported it."""

    agent: str
    provider: str
    model: str
    at: datetime
    usage: TokenUsage
    seconds: float
    retries: int


@dataclass(frozen=True)
class Origin:
    """The earlier run that a result was taken over from (ADR-051)."""

    run_id: str
    #: Unknown after ``memory forget``, which deletes the campaign and can leave its runs.
    started_at: datetime | None


@dataclass(frozen=True)
class StepReport:
    """A step with what its model calls used."""

    state: StepState
    #: The status, or "interrupted" for a step that ran when the process stopped.
    status: str
    name: str
    optional: bool
    seconds: float | None
    calls: tuple[Call, ...]
    fallback_from: str | None
    result: Artifact | None
    title: str | None
    text: TextLink | None
    #: This run did not do the step, so it has no times and no calls.
    taken_from: Origin | None = None

    @property
    def usage(self) -> TokenUsage:
        return sum((call.usage for call in self.calls), TokenUsage())

    @property
    def retries(self) -> int:
        return sum(call.retries for call in self.calls)

    @property
    def models(self) -> list[str]:
        """Provider and model of the calls, in the order of their first use."""
        return list(dict.fromkeys(f"{call.provider}/{call.model}" for call in self.calls))

    @property
    def waiting(self) -> bool:
        return self.status == StepStatus.WAITING_FOR_APPROVAL.value


@dataclass(frozen=True)
class RunReport:
    """A run with its steps. ``record`` is missing until its first checkpoint."""

    run_id: str
    record: RunRecord | None
    status: str
    running: bool
    pausing: bool
    error: str | None
    campaign: CampaignLink | None
    steps: tuple[StepReport, ...] = ()
    #: Another program on the same data executes it: a second server or the command line.
    #: Only there can it be stopped.
    elsewhere: bool = False
    #: The record had no room for the first events, so the numbers of early steps are low.
    events_cut: bool = False
    limits: BudgetLimits = field(default_factory=BudgetLimits)

    @property
    def simulated(self) -> bool:
        return self.record is not None and is_simulated(self.record)

    @property
    def can_resume(self) -> bool:
        return not self.running and self.record is not None and self.status in _RESUMABLE

    @property
    def can_pause(self) -> bool:
        """A run without a step left to start would only end."""
        pending = any(step.status == StepStatus.PENDING.value for step in self.steps)
        return self.running and not self.elsewhere and not self.pausing and pending

    @property
    def can_cancel(self) -> bool:
        if self.running:
            return not self.elsewhere
        return self.record is not None and self.status not in _OVER

    @property
    def can_decide(self) -> bool:
        """Whether a step that waits can be approved or rejected now."""
        return not self.running and any(step.waiting for step in self.steps)

    @property
    def can_delete(self) -> bool:
        """Whether its record can be deleted alone. That of a campaign's run goes with it."""
        return self.campaign is None and not self.running


@dataclass(frozen=True)
class StepDetail:
    """The result of a step for reading: what it says, on what basis, and its review."""

    run: RunReport
    step: StepReport
    findings: Findings
    review: Artifact | None


class RunViews:
    def __init__(self, runs: RunService, links: RunLinks) -> None:
        self._runs = runs
        self._links = links

    def page(
        self,
        scope: Scope,
        *,
        limit: int,
        status: str | None = None,
        after: tuple[str, str] | None = None,
    ) -> RunLines:
        """Runs, newest first. ``after`` is where the page before ended."""
        found = self._runs.runs(scope=scope)
        wanted = [
            (summary, state)
            for summary in found.runs
            if (state := self._status(summary, scope)) == status or status is None
        ]
        rest = [row for row in wanted if after is None or _place(row[0]) < after]
        shown = rest[:limit]
        links = self._links.campaigns(scope, [summary.run_id for summary, _ in shown])
        return RunLines(
            lines=[RunLine(summary, state, links.get(summary.run_id)) for summary, state in shown],
            total=len(wanted),
            unreadable=found.unreadable,
            next=_place(shown[-1][0]) if len(rest) > limit else None,
        )

    def _status(self, run: RunSummary | RunRecord, scope: Scope) -> str:
        """The status, or "interrupted" if the program that executed the run has stopped.

        A paused run can be in work too: the command line resumes it when the provider allows
        (``--auto-resume``), and holds it until then.
        """
        if run.status in _EXECUTING or run.status is RunStatus.PAUSED:
            running = self._runs.is_running(run.run_id, scope=scope)
            if running or self._runs.runs_elsewhere(run.run_id):
                return RunStatus.RUNNING.value
        return INTERRUPTED if run.status in _EXECUTING else run.status.value

    def report(self, scope: Scope, run_id: str) -> RunReport:
        """A run with the numbers of its steps.

        Raises:
            RunNotFoundError: unknown in this scope.
            RunStoreError: if its record cannot be read.
        """
        # In this order: a run that has ended made its last checkpoint before.
        running = self._runs.is_running(run_id, scope=scope)
        error = self._runs.error(run_id, scope=scope)
        record = self._runs.record(run_id, scope=scope)
        if record is None and not running and error is None:
            raise RunNotFoundError(f"Run {run_id!r} not found.")
        campaign = self._links.campaigns(scope, [run_id]).get(run_id)
        if record is None:
            status = STARTING if running else RunStatus.FAILED.value
            return RunReport(run_id, None, status, running, False, error, campaign)
        # Not before: a lock has no scope, and an id from outside is no name for a file.
        elsewhere = self._runs.runs_elsewhere(run_id)
        if not running and not elsewhere and record.status in _EXECUTING:
            # The other server may have finished it since the record was read.
            record = self._runs.record(run_id, scope=scope) or record
        here, running = running, running or elsewhere
        texts = self._links.texts(scope, run_id) if campaign else {}
        return RunReport(
            run_id,
            record,
            RunStatus.RUNNING.value if running else self._status(record, scope),
            running,
            here and self._runs.engine.pausing(run_id, scope=scope),
            error,
            campaign,
            steps=tuple(self._steps(record, texts, running, self._origins(scope, record))),
            elsewhere=elsewhere,
            events_cut=len(record.events) >= MAX_EVENTS,
            limits=record.limits,
        )

    def step(self, scope: Scope, run_id: str, step_id: str) -> StepDetail:
        """One step with its result.

        Raises:
            NotFoundError: if the run or the step is unknown, or the step has no result.
        """
        run = self.report(scope, run_id)
        step = next((s for s in run.steps if s.state.step_id == step_id), None)
        if step is None or step.result is None or run.record is None:
            raise NotFoundError(f"Step {step_id!r} of run {run_id} has no result.")
        artifacts = run.record.artifacts
        checked = verdicts(artifacts.values())
        review = artifacts.get(step.state.review_artifact_id or "")
        return StepDetail(run, step, findings(step.result, checked), review)

    def _origins(self, scope: Scope, record: RunRecord) -> dict[str, Origin]:
        """The earlier runs that the record holds results of, by their id."""
        ids = {state.reused_from for state in record.steps.values() if state.reused_from}
        started = self._links.started(scope, ids)
        return {run_id: Origin(run_id, started.get(run_id)) for run_id in ids}

    def _steps(
        self,
        record: RunRecord,
        texts: dict[str, TextLink],
        running: bool,
        origins: dict[str, Origin],
    ) -> Iterable[StepReport]:
        registry = self._runs.engine.registry
        calls: dict[str | None, list[Call]] = {}
        fallbacks: dict[str | None, str] = {}
        for event in record.events:
            if event.type is EventType.LLM_CALL_FINISHED:
                calls.setdefault(event.step_id, []).append(_call(event))
            elif event.type is EventType.PROVIDER_FALLBACK:
                fallbacks[event.step_id] = str(event.data.get("from", ""))
        for step in record.definition.steps:
            state = record.steps.get(step.id) or StepState(step_id=step.id, agent=step.agent)
            stopped = state.status is StepStatus.RUNNING and not running
            result = record.artifacts.get(state.artifact_id or "")
            yield StepReport(
                state=state,
                status=INTERRUPTED if stopped else state.status.value,
                # The agent of an old run may come from a plugin that is gone.
                name=registry.spec(step.agent).name if step.agent in registry else step.id,
                optional=step.optional,
                seconds=None if stopped else _seconds(state),
                calls=tuple(calls.get(step.id, ())),
                fallback_from=fallbacks.get(step.id) or None,
                result=result,
                title=title_of(result.kind) if result else None,
                text=texts.get(result.id) if result else None,
                taken_from=origins.get(state.reused_from or ""),
            )


def _place(run: RunSummary) -> tuple[str, str]:
    """Where a run is in the list. The order is that of the run stores."""
    return run.created_at.astimezone(timezone.utc).isoformat(timespec="microseconds"), run.run_id


def _seconds(state: StepState) -> float | None:
    if state.started_at is None:
        return None
    if state.finished_at is None and state.status is not StepStatus.RUNNING:
        return None
    end = state.finished_at or datetime.now(timezone.utc)
    return max((end - state.started_at).total_seconds(), 0.0)


def _call(event: Event) -> Call:
    """The call of an event. A record of an older version can lack some of the values."""
    data = event.data
    return Call(
        agent=str(data.get("agent", "")),
        provider=str(data.get("provider", "?")),
        model=str(data.get("model", "?")),
        at=event.timestamp,
        usage=TokenUsage(
            prompt_tokens=int(_number(data.get("prompt_tokens"))),
            completion_tokens=int(_number(data.get("completion_tokens"))),
            complete=bool(data.get("usage_complete", False)),
        ),
        seconds=_number(data.get("latency_s")),
        retries=max(int(_number(data.get("attempts"))) - 1, 0),
    )


def _number(value: Any) -> float:
    return max(value, 0) if isinstance(value, (int, float)) else 0
