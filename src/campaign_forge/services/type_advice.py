"""A type of campaign that a model suggests for a brief (ADR-072).

It is advice for a person who has to choose. Code looks up what the model names and adds
nothing to it: without a usable answer there is no suggestion, and no type is put in its place.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from ..agents.schemas import BRIEF_KIND
from ..agents.schemas.planning import (
    WORKFLOW_OPTIONS_INPUT,
    PlanProposal,
    WorkflowOption,
)
from ..domain.artifacts import Artifact, ProducedBy
from ..domain.campaign import BriefDraft
from ..domain.scope import Scope
from ..exceptions import IncompleteBriefError, NotFoundError, OutputParsingError
from ..orchestration.planner import workflow_options
from ..orchestration.state import RunRecord, RunStatus
from ..orchestration.templates import get_template
from ..orchestration.type_advice import TYPE_ADVICE_ID, type_advice
from ..security.untrusted import strip_invisible
from .campaigns import CampaignService
from .runs import RunService

_PAUSES = {
    "rate limited": "The model provider answers no more questions for the moment.",
    "quota exhausted": "The quota at the model provider is used up.",
}
_UNREADABLE = "The model gave no answer that can be used."
_UNKNOWN = "The model named no type that this app has."
_SIMULATED = "The offline demo does not read the brief, so it suggests nothing."
_CANCELLED = "The request was cancelled."
_STOPPED = "The server stopped before there was an answer."


@dataclass(frozen=True)
class LeftOutStep:
    """An optional step, with the name that the plan shows."""

    id: str
    name: str


@dataclass(frozen=True)
class TypeSuggestion:
    """``id`` is the run that asks. A ``problem`` says why there is no suggestion."""

    id: str
    running: bool
    workflow: str | None = None
    leave_out: tuple[LeftOutStep, ...] = ()
    #: In the words of the model. Empty if it gave none.
    reason: str = ""
    problem: str | None = None
    #: Seconds that the provider asked to wait.
    retry_after: float | None = None
    simulated: bool = False


class TypeAdvisor:
    def __init__(self, campaigns: CampaignService, runs: RunService) -> None:
        self._campaigns = campaigns
        self._runs = runs

    def start(self, scope: Scope, brief: BriefDraft) -> TypeSuggestion:
        """Ask a model which type fits ``brief``.

        Raises:
            IncompleteBriefError: if the brief has not everything that a plan needs.
            CapacityError: if too many runs are executing.
        """
        if missing := brief.missing():
            raise IncompleteBriefError(missing)
        types = [get_template(kind.id) for kind in self._campaigns.types()]
        user = ProducedBy(agent_id="user")
        run_id = self._runs.start(
            type_advice(),
            {
                "brief": Artifact.from_model(BRIEF_KIND, brief.brief(), produced_by=user),
                WORKFLOW_OPTIONS_INPUT: workflow_options(types),
            },
            scope=scope,
        )
        return self.get(scope, run_id)

    def get(self, scope: Scope, suggestion_id: str) -> TypeSuggestion:
        """
        Raises:
            NotFoundError: unknown in this scope.
        """
        # In this order: a run that has ended made its last checkpoint before.
        running = self._runs.is_running(suggestion_id, scope=scope)
        error = self._runs.error(suggestion_id, scope=scope)
        record = self._runs.record(suggestion_id, scope=scope)
        if record is None:
            if not running and error is None:
                raise NotFoundError(f"Suggestion {suggestion_id!r} not found.")
            return TypeSuggestion(suggestion_id, running, problem=error)
        if record.definition.id != TYPE_ADVICE_ID:
            raise NotFoundError(f"Suggestion {suggestion_id!r} not found.")
        if not running:
            # Not before: a lock has no scope, and an id from outside is no name for a file.
            running = self._runs.runs_elsewhere(suggestion_id)
            if not running and record.status is RunStatus.RUNNING:
                # The other server may have finished it since the record was read.
                record = self._runs.record(suggestion_id, scope=scope) or record
        answer = record.outputs().get("proposal")
        # An answer can still arrive while a person cancels. The run is cancelled all the same.
        if answer is not None and record.status is not RunStatus.CANCELLED:
            return self._read(suggestion_id, answer)
        if running:
            return TypeSuggestion(suggestion_id, True)
        return TypeSuggestion(
            suggestion_id,
            False,
            problem=error or _problem(record),
            retry_after=record.resume_after,
        )

    def _read(self, suggestion_id: str, answer: Artifact) -> TypeSuggestion:
        if answer.produced_by.provider == "fake":
            return TypeSuggestion(suggestion_id, False, problem=_SIMULATED, simulated=True)
        proposal = answer.as_model(PlanProposal)
        name = proposal.template.strip()
        if name not in {kind.id for kind in self._campaigns.types()}:
            return TypeSuggestion(suggestion_id, False, problem=_UNKNOWN)
        definition = get_template(name)
        (offered,) = workflow_options([definition]).workflows
        return TypeSuggestion(
            suggestion_id,
            False,
            workflow=name,
            leave_out=tuple(
                LeftOutStep(step.id, self._runs.engine.registry.spec(step.agent).name)
                for step in definition.steps
                if step.id in _named(offered, proposal)
            ),
            reason=_one_line(proposal.rationale),
        )


def _one_line(text: str) -> str:
    """Words of a model as plain text: nothing that hides, reorders or controls.

    Only control characters go besides the invisible ones: others that show nothing can join
    the parts of an emoji.
    """
    shown = (c for c in strip_invisible(text) if c.isspace() or unicodedata.category(c) != "Cc")
    return " ".join("".join(shown).split())


def _named(offered: WorkflowOption, proposal: PlanProposal) -> set[str]:
    """The steps that the model would leave out and that can be left out."""
    return set(offered.optional_steps) & {step.strip() for step in proposal.disabled_steps}


def _problem(record: RunRecord) -> str:
    if record.status is RunStatus.PAUSED and record.status_reason in _PAUSES:
        return _PAUSES[record.status_reason]
    if record.status is RunStatus.CANCELLED:
        return _CANCELLED
    if record.status is RunStatus.RUNNING:
        # No server asks any more. The reason of this status is a note such as "resumed".
        return _STOPPED
    step = next(iter(record.steps.values()))
    if step.error_type == OutputParsingError.__name__:
        return _UNREADABLE
    return step.error or record.status_reason or _STOPPED
