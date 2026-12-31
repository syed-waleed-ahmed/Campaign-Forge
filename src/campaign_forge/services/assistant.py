"""The assistant of a campaign: answers from its data, and changes that wait for the user
(ADR-062).

An answer is written by a run of one step, like everything a model writes, but not by a run
of the campaign: it does not take the place of a generation, and the conversation is in no
run file. What the model proposes is checked here when it arrives and again when the user
applies it, and it is applied by the services that a click by hand uses.
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from ..agents.assistant import AGENT_ID, assistant_registry
from ..agents.parts import part_called
from ..core.budget import BudgetLimits
from ..domain.assistant import (
    MAX_PROPOSALS,
    QUESTION_INPUT,
    QUESTION_KIND,
    AssistantReply,
    AssistantTurn,
    BriefProposal,
    CampaignQuestion,
    FactProposal,
    FieldChange,
    GenerateProposal,
    Proposal,
    RefineProposal,
    StoredProposal,
    TurnState,
)
from ..domain.brief import OPTION_LABELS
from ..domain.campaign import BriefDraft
from ..domain.facts import Fact, FactDraft
from ..domain.refine import MAX_INSTRUCTION, ProposalState
from ..domain.scope import Scope
from ..evaluation.facts import value_problem
from ..exceptions import (
    CampaignForgeError,
    ConflictError,
    IncompleteBriefError,
    NotFoundError,
)
from ..orchestration.definition import StepDefinition, WorkflowDefinition
from ..orchestration.engine import WorkflowEngine, new_run_id
from ..orchestration.state import RunRecord, RunStatus
from ..orchestration.store import InMemoryRunStore
from ..security.untrusted import strip_invisible
from ..storage import Answer, AssistantStore
from ..storage.campaigns import is_simulated
from .assistant_context import campaign_question, unknown_numbers
from .campaigns import CampaignService, CampaignType, CampaignView, Content
from .facts import FactService
from .refine import RefineService
from .results import ResultsService
from .runs import RunService

#: Model calls for one answer when nothing has to be repaired.
EXPECTED_CALLS = 1
#: The messages that are shown. Older ones stay until the conversation is deleted.
SHOWN_TURNS = 50

_DEFINITION = WorkflowDefinition(
    id="campaign-assistant",
    name="Answer about a campaign",
    inputs={QUESTION_INPUT: QUESTION_KIND},
    steps=(
        StepDefinition(
            id="answer", agent=AGENT_ID, inputs={QUESTION_INPUT: f"input:{QUESTION_INPUT}"}
        ),
    ),
    outputs={"reply": "step:answer"},
    # Room for one repair, and for one answer that is cut off.
    limits=BudgetLimits(
        max_llm_calls=3, max_total_tokens=24_000, max_wall_seconds=600, max_repairs=2
    ),
)
_SERVER_STOPPED = "The server stopped while it answered."


@dataclass(frozen=True)
class ProposalView:
    """A proposal as it is now."""

    proposal: StoredProposal
    #: Why it cannot be applied any more, if so. Only for open ones.
    outdated: str | None = None
    #: The text it is about, if it is about one that is still there.
    title: str | None = None


@dataclass(frozen=True)
class TurnView:
    turn: AssistantTurn
    proposals: tuple[ProposalView, ...]


@dataclass(frozen=True)
class Conversation:
    turns: tuple[TurnView, ...]
    #: Messages before the first one shown.
    older: int
    expected_calls: int = EXPECTED_CALLS


class _Refused(Exception):
    """A proposal that is not valid. The message says what was left out and why."""


class _Wish(BaseModel):
    """A proposal as the model wrote it."""

    action: str
    fields: dict[str, Any] = {}
    text: str = ""
    part: str = ""
    instruction: str = ""
    fact: str = ""
    value: str = ""


class AssistantService:
    """One conversation per campaign and user.

    Args:
        engine: Its router answers, and who listens to its events hears of these calls too.
            The runs of the assistant are kept in memory until they are over.
        runs: Makes the service that runs an engine in the way of this process.
    """

    def __init__(
        self,
        campaigns: CampaignService,
        facts: FactService,
        results: ResultsService,
        refine: RefineService,
        store: AssistantStore,
        engine: WorkflowEngine,
        runs: Callable[[WorkflowEngine], RunService],
    ) -> None:
        self._campaigns = campaigns
        self._facts = facts
        self._results = results
        self._refine = refine
        self._store = store
        self._memory = InMemoryRunStore()
        self.runs = runs(
            WorkflowEngine(
                assistant_registry(), engine.router, store=self._memory, events=engine.events
            )
        )
        self.runs.when_executed(self._finish)
        #: Between noting a question and starting its run, nobody may find it without one.
        self._starting = threading.RLock()

    # ------------------------------------------------------------------ #
    # Reading
    # ------------------------------------------------------------------ #
    def conversation(self, scope: Scope, campaign_id: str) -> Conversation:
        view = self._campaigns.view(scope, campaign_id)
        turns, older = self._turns(scope, campaign_id)
        proposals = self._store.proposals(scope, campaign_id)
        checked: dict[GenerateProposal, str | None] = {}
        return Conversation(
            turns=tuple(
                TurnView(
                    turn,
                    tuple(
                        self._shown(scope, view, proposal, checked)
                        for proposal in proposals
                        if proposal.turn_id == turn.id
                    ),
                )
                for turn in turns
            ),
            older=older,
        )

    def _turns(self, scope: Scope, campaign_id: str) -> tuple[list[AssistantTurn], int]:
        """The last turns. One whose run is gone is noted as such first."""
        turns, older = self._store.turns(scope, campaign_id, limit=SHOWN_TURNS)
        if turns and turns[-1].state is TurnState.WORKING:
            self._settle(scope, turns[-1].run_id)
            turns, older = self._store.turns(scope, campaign_id, limit=SHOWN_TURNS)
        return turns, older

    def _settle(self, scope: Scope, run_id: str) -> None:
        with self._starting:
            # In this order: a run that has ended made its last checkpoint before.
            if self.runs.is_running(run_id, scope=scope) or self.runs.runs_elsewhere(run_id):
                return
            record = self.runs.record(run_id, scope=scope)
        if record is not None:
            self._finish(record)
        else:
            error = self.runs.error(run_id, scope=scope) or _SERVER_STOPPED
            self._store.give_up(scope, run_id, TurnState.FAILED, error)

    def _shown(
        self,
        scope: Scope,
        view: CampaignView,
        stored: StoredProposal,
        checked: dict[GenerateProposal, str | None],
    ) -> ProposalView:
        """``checked``: a plan takes a while, and a long conversation proposes the same again."""
        change = stored.change
        content = _content(view, change.item_id) if change.kind == "refine_text" else None
        outdated = None
        if stored.state is ProposalState.OPEN:
            if not isinstance(change, GenerateProposal):
                outdated = self._outdated(scope, view, change)
            elif change in checked:
                outdated = checked[change]
            else:
                outdated = checked[change] = self._outdated(scope, view, change)
        return ProposalView(stored, outdated, content.title if content else None)

    def _outdated(self, scope: Scope, view: CampaignView, change: Proposal) -> str | None:
        try:
            self._check(scope, view, change)
        except (ConflictError, IncompleteBriefError) as exc:
            return str(exc)
        return None

    # ------------------------------------------------------------------ #
    # Asking
    # ------------------------------------------------------------------ #
    def ask(
        self, scope: Scope, campaign_id: str, question: str, *, about: str | None = None
    ) -> None:
        """Start answering ``question``. ``about`` is the text that is open.

        Raises:
            NotFoundError: if the campaign or the text is unknown in this scope.
            ConflictError: if another question is being answered.
            CapacityError: if too many answers are being written.
        """
        view = self._campaigns.view(scope, campaign_id)
        if about is not None and _content(view, about) is None:
            raise NotFoundError(f"Content {about!r} not found.")
        run_id = new_run_id()
        with self._starting:
            turns, _ = self._turns(scope, campaign_id)
            asked = self._question(scope, view, question, about, turns)
            self._store.ask(scope, campaign_id, question=question, about=about, run_id=run_id)
            try:
                self._start(scope, run_id, asked)
            except Exception:
                self._store.withdraw(scope, run_id)
                raise

    def ask_again(self, scope: Scope, campaign_id: str) -> None:
        """Answer the last question once more, with the campaign as it is now.

        Raises:
            ConflictError: if the last question has an answer or is being answered.
        """
        view = self._campaigns.view(scope, campaign_id)
        run_id = new_run_id()
        with self._starting:
            turns, _ = self._turns(scope, campaign_id)
            if not turns or turns[-1].state not in (TurnState.FAILED, TurnState.STOPPED):
                raise ConflictError("There is no question without an answer.")
            turn = turns[-1]
            about = turn.about if turn.about and _content(view, turn.about) else None
            asked = self._question(scope, view, turn.question, about, turns[:-1])
            self._store.ask_again(scope, turn, run_id=run_id)
            try:
                self._start(scope, run_id, asked)
            except Exception as exc:
                self._store.give_up(scope, run_id, turn.state, str(exc))
                raise

    def _question(
        self,
        scope: Scope,
        view: CampaignView,
        question: str,
        about: str | None,
        turns: list[AssistantTurn],
    ) -> CampaignQuestion:
        kind = self._type(view)
        return campaign_question(
            question,
            view,
            type_name=kind.name,
            deliverables=kind.deliverables,
            facts=self._facts.view(scope, view.campaign.id).lines,
            results=self._results.view(scope, view.campaign.id),
            about=about,
            turns=turns,
            proposals=self._store.proposals(scope, view.campaign.id),
        )

    def _start(self, scope: Scope, run_id: str, asked: CampaignQuestion) -> None:
        self.runs.start(_DEFINITION, {QUESTION_INPUT: asked}, scope=scope, run_id=run_id)

    def stop(self, scope: Scope, campaign_id: str) -> None:
        """Wait no longer for an answer. One that arrives later is not kept."""
        self._campaigns.view(scope, campaign_id)
        turns, _ = self._turns(scope, campaign_id)
        if not turns or turns[-1].state is not TurnState.WORKING:
            raise ConflictError("No question is being answered.")
        run_id = turns[-1].run_id
        self._store.give_up(scope, run_id, TurnState.STOPPED)
        self._cancel(scope, run_id)

    def clear(self, scope: Scope, campaign_id: str) -> None:
        """Delete the conversation. What was applied stays."""
        self._campaigns.view(scope, campaign_id)
        turns, _ = self._store.turns(scope, campaign_id, limit=1)
        self._store.clear(scope, campaign_id)
        if turns and turns[-1].state is TurnState.WORKING:
            self._cancel(scope, turns[-1].run_id)

    def _cancel(self, scope: Scope, run_id: str) -> None:
        with contextlib.suppress(CampaignForgeError):  # it has just ended
            self.runs.cancel(run_id, scope=scope)

    def _finish(self, record: RunRecord) -> None:
        """Keep what a run has brought. Nothing of the run itself stays."""
        scope, run_id = record.scope, record.run_id
        reply = record.outputs().get("reply")
        if reply is not None:
            asked = record.inputs[QUESTION_INPUT].as_model(CampaignQuestion)
            self._keep(record, asked, reply.as_model(AssistantReply), is_simulated(reply))
        elif record.status is RunStatus.CANCELLED:
            self._store.give_up(scope, run_id, TurnState.STOPPED)
        else:
            error = next((s.error for s in record.steps.values() if s.error), None)
            error = error or _PAUSES.get(record.status_reason or "", _TOO_MUCH)
            self._store.give_up(scope, run_id, TurnState.FAILED, error, record.resume_after)
        self._memory.delete(run_id, scope)

    def _keep(
        self, record: RunRecord, asked: CampaignQuestion, reply: AssistantReply, simulated: bool
    ) -> None:
        scope = record.scope
        campaign_id = self._store.campaign_of(scope, record.run_id)
        if campaign_id is None:  # the conversation was deleted
            return
        proposals, refused = self._valid(scope, campaign_id, reply.proposals)
        answer = strip_invisible(reply.answer)
        source = record.outputs()["reply"].produced_by
        self._store.answer(
            scope,
            record.run_id,
            Answer(
                text=answer,
                summary=strip_invisible(reply.summary),
                proposals=tuple(proposals),
                refused=tuple(refused),
                unknown_numbers=unknown_numbers(answer, asked),
                model=source.model,
                simulated=simulated,
            ),
        )

    # ------------------------------------------------------------------ #
    # Proposals
    # ------------------------------------------------------------------ #
    def _valid(
        self, scope: Scope, campaign_id: str, raw: list[Any]
    ) -> tuple[list[Proposal], list[str]]:
        """The proposals that can be applied now, and why the others were left out."""
        view = self._campaigns.view(scope, campaign_id)
        proposals: list[Proposal] = []
        refused: list[str] = []
        for value in raw:
            try:
                if len(proposals) == MAX_PROPOSALS:
                    raise _Refused(f"More than {MAX_PROPOSALS} proposals at once.")
                proposal = self._read(scope, view, value)
                self._check(scope, view, proposal)
            except (_Refused, ConflictError, IncompleteBriefError) as exc:
                refused.append(str(exc))
            else:
                if proposal not in proposals:
                    proposals.append(proposal)
        return proposals, list(dict.fromkeys(refused))[:MAX_PROPOSALS]

    def _read(self, scope: Scope, view: CampaignView, value: Any) -> Proposal:
        """A proposal of the model with everything that it names looked up by code."""
        try:
            if isinstance(value, dict):  # a model writes null for what it leaves out
                value = {name: part for name, part in value.items() if part is not None}
            wish = _Wish.model_validate(value)
        except ValidationError:
            raise _Refused("A proposal that was not complete.") from None
        if wish.action == "change_brief":
            return _brief_proposal(view.campaign.brief, wish.fields)
        if wish.action == "change_fact":
            return _fact_proposal(view.review.sheet.facts, wish)
        if wish.action == "refine_text":
            return self._refine_proposal(scope, view, wish)
        if wish.action == "generate_text":
            return self._generate_proposal(scope, view, wish.text)
        raise _Refused(f"An action that does not exist: {_quoted(wish.action)}.")

    def _refine_proposal(self, scope: Scope, view: CampaignView, wish: _Wish) -> RefineProposal:
        content = next((c for c in view.content if c.item.name == wish.text), None)
        if content is None:
            raise _Refused(f"A change of a text that is not there: {_quoted(wish.text)}.")
        about = self._refine.about(scope, view.campaign.id, content.item.id)
        if about.refused:
            raise _Refused(f"A change of {content.title}. {about.refused}")
        part = part_called(wish.part, about.parts) if wish.part else ""
        if part is None:
            raise _Refused(f"{content.title} has no part {_quoted(wish.part)}.")
        if not part and about.whole_refused:
            raise _Refused(f"A change of {content.title}. {about.whole_refused}")
        instruction = " ".join(strip_invisible(wish.instruction).split())
        if not 0 < len(instruction) <= MAX_INSTRUCTION:
            raise _Refused(f"A change of {content.title} without a usable instruction.")
        return RefineProposal(
            item_id=content.item.id,
            version=content.newest,
            part=part,
            instruction=instruction,
        )

    def _generate_proposal(self, scope: Scope, view: CampaignView, name: str) -> GenerateProposal:
        if name not in {d.name for d in self._type(view).deliverables}:
            raise _Refused(f"A text that this campaign does not have: {_quoted(name)}.")
        return self._planned(scope, view, name)

    def _planned(self, scope: Scope, view: CampaignView, name: str) -> GenerateProposal:
        """What writing ``name`` again writes and costs with the campaign as it is now."""
        plan = self._campaigns.plan(scope, view.campaign.id, only=name)
        writes = tuple(text.title for text in plan.deliverables if text.change != "kept")
        return GenerateProposal(name=name, writes=writes, expected_calls=plan.expected_calls)

    def _check(self, scope: Scope, view: CampaignView, change: Proposal) -> None:
        """Whether a proposal still is what the user sees.

        Raises:
            ConflictError: if what it is about has changed since.
            IncompleteBriefError: if a text cannot be generated any more.
        """
        if isinstance(change, BriefProposal):
            brief = view.campaign.brief.model_dump(mode="json")
            for field in change.changes:
                if brief.get(field.field) != field.old:
                    raise ConflictError(f"The brief has another {_label(field.field)} by now.")
        elif isinstance(change, FactProposal):
            _fact(view, change)
        elif isinstance(change, RefineProposal):
            content = _content(view, change.item_id)
            if content is None:
                raise ConflictError("This text is not there any more.")
            if content.newest != change.version:
                raise ConflictError(
                    f"It was proposed for version {change.version} of the text. "
                    f"Version {content.newest} is the newest now."
                )
        else:
            try:
                planned = self._planned(scope, view, change.name)
            except NotFoundError as exc:  # the campaign has another type by now
                raise ConflictError(str(exc)) from None
            if planned != change:
                raise ConflictError(
                    "The plan has changed since. Ask again to see what it writes now."
                )

    def apply(self, scope: Scope, campaign_id: str, proposal_id: str, *, revision: int) -> None:
        """Carry out a proposal, as the user asks, in the way of a click by hand.

        Raises:
            NotFoundError: if this campaign has no such proposal.
            ConflictError: if it was decided before, the campaign changed after ``revision``,
                or what it is about has changed.
            CapacityError: if too many runs are executing. The proposal stays open.
        """
        view = self._campaigns.view(scope, campaign_id)
        change = self._store.proposal(scope, campaign_id, proposal_id).change
        if view.campaign.revision != revision:
            raise ConflictError(
                "The campaign was changed after you opened it. Look at the proposal again."
            )
        # First of all: of two clicks at once, only one carries it out.
        self._store.decide(scope, proposal_id, ProposalState.APPLIED)
        try:
            self._check(scope, view, change)
            self._carry_out(scope, view, change)
        except Exception:
            self._store.reopen(scope, proposal_id)
            raise

    def _carry_out(self, scope: Scope, view: CampaignView, change: Proposal) -> None:
        campaign = view.campaign
        if isinstance(change, BriefProposal):
            new = {field.field: field.new for field in change.changes}
            brief = BriefDraft.model_validate({**campaign.brief.model_dump(), **new})
            self._campaigns.update(scope, campaign.id, revision=campaign.revision, brief=brief)
        elif isinstance(change, FactProposal):
            fact = _fact(view, change)
            draft = _with_value(fact, change.new)
            self._facts.update(scope, campaign.id, fact.id, draft, revision=change.revision)
        elif isinstance(change, RefineProposal):
            self._refine.refine(
                scope,
                campaign.id,
                change.item_id,
                base=change.version,
                part=change.part,
                instruction=change.instruction,
            )
        else:
            self._campaigns.generate(
                scope,
                campaign.id,
                revision=campaign.revision,
                only=change.name,
                expected_calls=change.expected_calls,
            )

    def dismiss(self, scope: Scope, campaign_id: str, proposal_id: str) -> None:
        """Note that the user does not want it.

        Raises:
            ConflictError: if it was decided before.
        """
        self._store.proposal(scope, campaign_id, proposal_id)
        self._store.decide(scope, proposal_id, ProposalState.DISMISSED)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _type(self, view: CampaignView) -> CampaignType:
        return next(t for t in self._campaigns.types() if t.id == view.campaign.workflow)


#: Why an answer had to wait, by the reason of the pause.
_PAUSES: Mapping[str, str] = {
    "rate limited": "The model provider answers no more questions for the moment.",
    "quota exhausted": "The quota at the model provider is used up.",
}
_TOO_MUCH = "The answer took more than one question may use. Ask for less at once."


def _brief_proposal(brief: BriefDraft, fields: Mapping[str, Any]) -> BriefProposal:
    """The change of the brief with the values that the fields have now."""
    now = brief.model_dump(mode="json")
    changes = []
    for name, value in fields.items():
        if name not in now:
            raise _Refused(f"A field that the brief does not have: {_quoted(name)}.")
        try:
            clean = BriefDraft.model_validate({name: _visible(value)}).model_dump(mode="json")[name]
        except ValidationError as exc:
            raise _Refused(f"A new {_label(name)} that is not valid: {_reason(exc)}.") from None
        if not clean and name not in OPTION_LABELS:
            raise _Refused(f"An empty {_label(name)}. The brief needs one.")
        if clean != now[name]:
            changes.append(FieldChange(field=name, old=now[name], new=clean))
    if not changes:
        raise _Refused("A change of the brief to what it says already.")
    return BriefProposal(changes=tuple(changes))


def _fact_proposal(facts: Sequence[Fact], wish: _Wish) -> FactProposal:
    """A new value of the fact that the model names, checked like one that is typed in."""
    named = [fact for fact in facts if _same_name(fact.label, wish.fact)]
    if not named:
        raise _Refused(f"A fact that is not on the fact sheet: {_quoted(wish.fact)}.")
    if len(named) > 1:
        raise _Refused(f"A fact whose name is on the fact sheet twice: {_quoted(wish.fact)}.")
    (fact,) = named
    try:
        new = _with_value(fact, strip_invisible(wish.value)).value
    except ValidationError as exc:
        raise _Refused(f"A new {fact.label} that is not valid: {_reason(exc)}.") from None
    if problem := value_problem(fact.kind, new):
        raise _Refused(f"A new {fact.label} that is not valid. {problem}")
    if new == fact.value:
        raise _Refused(f"A change of {fact.label} to what the fact sheet says already.")
    return FactProposal(
        fact_id=fact.id,
        revision=fact.revision,
        label=fact.label,
        old=fact.value,
        new=new,
        source=fact.source,
    )


def _fact(view: CampaignView, change: FactProposal) -> Fact:
    """The fact that a proposal is about.

    Raises:
        ConflictError: if it is not as the user saw it any more.
    """
    fact = next((f for f in view.review.sheet.facts if f.id == change.fact_id), None)
    if fact is None:
        raise ConflictError("This fact is not on the fact sheet any more.")
    if fact.revision != change.revision:
        by = f" by {fact.changed_by}" if fact.changed_by else ""
        raise ConflictError(f"{fact.label} was changed{by} since. It is {fact.value!r} now.")
    return fact


def _with_value(fact: Fact, value: str) -> FactDraft:
    return FactDraft(label=fact.label, kind=fact.kind, value=value, source=fact.source)


def _same_name(label: str, name: str) -> bool:
    """The model saw the label on one line, and may write its capitals in another way."""
    one, other = (" ".join(strip_invisible(text).split()).casefold() for text in (label, name))
    return one == other


def _visible(value: Any) -> Any:
    """Without characters that the user could not see before applying the text."""
    if isinstance(value, str):
        return strip_invisible(value)
    return [_visible(item) for item in value] if isinstance(value, list) else value


def _reason(exc: ValidationError) -> str:
    error = exc.errors()[0]
    message = error["msg"].removeprefix("Value error, ").rstrip(".")
    inside = "".join(f"{part}: " for part in error["loc"][1:] if isinstance(part, str))
    return inside + message[:1].lower() + message[1:]


#: The fields whose names do not fit into a sentence.
_FIELD_NAMES: Mapping[str, str] = {
    "duration_weeks": "duration",
    "exclusions": "list of what must not be said",
    "key_messages": "list of key messages",
}


def _label(field: str) -> str:
    return _FIELD_NAMES.get(field, field.replace("_", " "))


def _quoted(name: str) -> str:
    return f'"{" ".join(strip_invisible(name).split())[:60]}"'


def _content(view: CampaignView, item_id: str) -> Content | None:
    return next((content for content in view.content if content.item.id == item_id), None)
