"""Changing one text on request, and options to choose from (ADR-061).

Both are one-step runs of the campaign: in its record, with a budget, and they can be
cancelled, paused and resumed like any other. A change becomes a new version when it is
finished. If the text was edited meanwhile, the change waits for a person instead, in the
same place as options.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from ..agents.library.options import WRITERS, OptionWriterAgent
from ..agents.library.refine import as_json
from ..agents.parts import PartEdit, part_at, parts_of, without_computed
from ..agents.schemas import BRAND_KIND, BRIEF_KIND, CORE_COPY_KIND
from ..core.agent import AgentSpec
from ..core.budget import BudgetLimits
from ..domain.artifacts import Artifact, ProducedBy
from ..domain.campaign import CampaignRun, ContentVersion, VersionOrigin
from ..domain.origin import changed_from
from ..domain.refine import (
    CHANGE_INPUT,
    CHANGE_KIND,
    OPTION_REQUEST_INPUT,
    OPTION_REQUEST_KIND,
    OptionRequest,
    OptionSet,
    ProposalState,
    TextChange,
    TextOptions,
)
from ..domain.review import PREVIOUS_DRAFT_INPUT, REVIEW_FEEDBACK_INPUT
from ..domain.scope import Scope
from ..exceptions import (
    CapacityError,
    ConflictError,
    IncompleteBriefError,
    NotFoundError,
    RunStoreError,
)
from ..orchestration.definition import StepDefinition, WorkflowDefinition
from ..orchestration.edits import edited_artifact
from ..orchestration.state import RunRecord, RunStatus
from ..storage import CampaignStore, OptionStore
from .brands import check_brand, digests_of
from .campaigns import CampaignService, CampaignView, Content
from .compare import Difference, compare, pairs
from .runs import RunService

REFINE_WORKFLOW, OPTIONS_WORKFLOW = "refine-text", "text-options"
#: The model calls that a change or a set of options needs when nothing has to be repaired.
EXPECTED_CALLS = 1
#: Room for one repair, and for one answer that is cut off, in the text and the context.
_LIMITS = BudgetLimits(
    max_llm_calls=4, max_total_tokens=40_000, max_wall_seconds=900, max_revisions=0, max_repairs=2
)
#: How many characters of text fit in one token of an answer, on the safe side.
_CHARS_PER_TOKEN = 3.5

_STEPWISE = (
    "This text is written in several steps, so it cannot be changed by a request. "
    "Edit it, or generate it again."
)
_NO_RECORD = (
    "The run that wrote this text cannot be read any more, so its writer does not know what "
    "the text is based on. Edit the text, or generate it again."
)
_COPIED = (
    "This text is a copy from another campaign, so its writer does not know what the text is "
    "based on. Edit the text, or generate it again."
)
_TOO_LONG = "The whole text is too long for one answer. Choose one part of it."

#: What became of the last request: a new version, something that waits for a person, or
#: an answer that was the same as the text.
Outcome = Literal["version", "waiting", "unchanged"]


@dataclass(frozen=True)
class OfferedOptions:
    """A set of options next to the text as it is now."""

    options: OptionSet
    #: The part in the newest version, or ``None`` if it is not there any more.
    now: Any
    #: A person changed the part after the options were asked for.
    changed: bool
    #: What taking a finished change would do to the newest version. Not for options.
    difference: Difference | None = None


@dataclass(frozen=True)
class Refinable:
    """What can be asked for in one text."""

    #: Why nothing can be asked for, if so.
    refused: str | None
    #: Why the whole text cannot be changed at once, if so.
    whole_refused: str | None
    #: Every part that can be changed alone, such as ``emails.1`` and ``emails.1.subject``.
    parts: tuple[str, ...]
    offers: tuple[OfferedOptions, ...]
    #: What the last run of the campaign did here, if it was for this text and is over.
    outcome: Outcome | None
    expected_calls: int = EXPECTED_CALLS
    max_calls: int = _LIMITS.max_llm_calls


@dataclass(frozen=True)
class _Writer:
    """The agent that wrote a text, with what it knew."""

    spec: AgentSpec
    inputs: Mapping[str, Artifact]


class RefineService:
    def __init__(
        self,
        campaigns: CampaignService,
        store: CampaignStore,
        options: OptionStore,
        runs: RunService,
    ) -> None:
        self._campaigns = campaigns
        self._store = store
        self._options = options
        self._runs = runs
        campaigns.take_over_with(REFINE_WORKFLOW, self._take_over_change)
        campaigns.take_over_with(OPTIONS_WORKFLOW, self._take_over_options)

    # ------------------------------------------------------------------ #
    # Reading
    # ------------------------------------------------------------------ #
    def about(self, scope: Scope, campaign_id: str, item_id: str) -> Refinable:
        """What can be asked for in a text, and what waits for a decision."""
        view = self._campaigns.view(scope, campaign_id)
        content = _content(view, item_id)
        data = content.version.artifact.data
        refused = whole_refused = None
        try:
            writer = self._writer(scope, view, content)
            whole_refused = _whole_refused(writer.spec, data)
        except (ConflictError, IncompleteBriefError) as exc:
            refused = str(exc)
        return Refinable(
            refused=refused,
            whole_refused=whole_refused,
            parts=() if refused else tuple(parts_of(content.item.kind, data)),
            offers=tuple(
                self._offered(scope, content, options)
                for options in self._options.of_item(scope, item_id)
            ),
            outcome=self._outcome(scope, view, content),
        )

    def _offered(self, scope: Scope, content: Content, options: OptionSet) -> OfferedOptions:
        source = self._store.version(scope, content.item, options.version).artifact.data
        newest = content.version.artifact.data
        place = located(source, options.part, newest)
        if place is None:
            return OfferedOptions(options, None, True)
        now = without_computed(part_at(newest, place))
        changed = now != without_computed(part_at(source, options.part))
        difference = None
        if options.origin is VersionOrigin.REFINED:
            try:
                after = _with_option(content.version, source, options, options.options.options[0])
                difference = compare(newest, after.data)
            except ConflictError:  # it does not fit any more; taking it says why
                pass
        return OfferedOptions(options, now, changed, difference)

    def _outcome(self, scope: Scope, view: CampaignView, content: Content) -> Outcome | None:
        run = view.run
        if run is None or run.change is None or run.status != RunStatus.COMPLETED.value:
            return None
        if run.change.item_id != content.item.id:
            return None
        waiting = self._options.of_run(scope, run.run.run_id)
        if waiting is not None:
            return "waiting" if waiting.state is ProposalState.OPEN else None
        versions = self._store.versions(scope, content.item)
        written = any(v.run_id == run.run.run_id for v in versions)
        return "version" if written else "unchanged"

    # ------------------------------------------------------------------ #
    # Asking
    # ------------------------------------------------------------------ #
    def refine(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        *,
        base: int,
        part: str,
        instruction: str,
    ) -> None:
        """Start the run that changes a text, or one part of it, as ``instruction`` says.

        Raises:
            ConflictError: if there is a newer version than ``base``, a run is not over, or
                the text cannot be changed like this.
            NotFoundError: if the text has no such part.
            IncompleteBriefError: if the brief has gaps.
            CapacityError: if too many runs are executing.
        """
        view, content = self._open(scope, campaign_id, item_id, base)
        writer = self._writer(scope, view, content)
        artifact = content.version.artifact
        if part:
            _check_part(content, part)
        elif reason := _whole_refused(writer.spec, artifact.data):
            raise ConflictError(reason)
        change = TextChange(item_id=item_id, version=base, part=part, instruction=instruction)
        self._start(
            scope,
            view,
            REFINE_WORKFLOW,
            f"Change of {content.title}",
            content.item.name,
            writer.spec,
            {
                **writer.inputs,
                PREVIOUS_DRAFT_INPUT: artifact,
                CHANGE_INPUT: _from_user(CHANGE_KIND, change),
            },
            item_id,
        )

    def offer(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        *,
        base: int,
        part: str,
        instruction: str = "",
        count: int = 3,
    ) -> None:
        """Start the run that writes ``count`` options for one part. Raises as :meth:`refine`."""
        view, content = self._open(scope, campaign_id, item_id, base)
        writer = self._writer(scope, view, content)
        _check_part(content, part)
        artifact = content.version.artifact
        spec = self._runs.engine.registry.spec(OptionWriterAgent.spec.id)
        room = spec.limits.max_tokens * _CHARS_PER_TOKEN
        if len(as_json(part_at(artifact.data, part))) * count > room:
            raise ConflictError("This part is too long for several options. Choose a shorter one.")
        request = OptionRequest(
            item_id=item_id,
            version=base,
            part=part,
            instruction=instruction,
            count=count,
            kind=artifact.kind,
            data=artifact.data,
        )
        known = {item.name for item in spec.inputs}
        self._start(
            scope,
            view,
            OPTIONS_WORKFLOW,
            f"Options for {content.title}",
            "options",
            spec,
            {
                **{name: value for name, value in writer.inputs.items() if name in known},
                OPTION_REQUEST_INPUT: _from_user(OPTION_REQUEST_KIND, request),
            },
            item_id,
        )

    def _open(
        self, scope: Scope, campaign_id: str, item_id: str, base: int
    ) -> tuple[CampaignView, Content]:
        """The campaign and its text, if a request can start now."""
        view = self._campaigns.view(scope, campaign_id)
        content = _content(view, item_id)
        if content.newest != base:
            raise ConflictError(
                f"Version {content.newest} was saved after you opened version {base}. "
                "Look at it before you ask for a change."
            )
        run = view.run
        # A failed generation can still go on. Another run would take that away from it.
        if run is not None and (run.blocks_new_run or (run.can_resume and run.change is None)):
            raise ConflictError(
                f"The last run is {run.status}. Finish or cancel it before you ask for a change."
            )
        return view, content

    def _start(
        self,
        scope: Scope,
        view: CampaignView,
        workflow: str,
        name: str,
        output: str,
        spec: AgentSpec,
        inputs: Mapping[str, Artifact],
        item_id: str,
    ) -> None:
        definition = WorkflowDefinition(
            id=workflow,
            name=name,
            inputs={key: value.kind for key, value in inputs.items()},
            steps=(
                StepDefinition(
                    id="write", agent=spec.id, inputs={key: f"input:{key}" for key in inputs}
                ),
            ),
            outputs={output: "step:write"},
            limits=_LIMITS,
        )
        self._campaigns.start_run(
            scope,
            view.campaign,
            definition,
            inputs,
            brands=digests_of(view.brand),
            after=view.run,
            change_of=item_id,
        )

    def _writer(self, scope: Scope, view: CampaignView, content: Content) -> _Writer:
        """Who wrote the text and from what, with the brief, the brand and the core copy as they
        are now.

        Raises:
            ConflictError: if the text cannot be changed by a request, or the brand of the
                campaign was deleted.
            IncompleteBriefError: if the brief has gaps.
        """
        if content.item.kind not in WRITERS:
            raise ConflictError(_STEPWISE)
        found = self._written_from(scope, content)
        if found is None:
            written_here = any(v.run_id for v in self._store.versions(scope, content.item))
            raise ConflictError(_NO_RECORD if written_here else _COPIED)
        agent, inputs = found
        registry = self._runs.engine.registry
        if agent not in registry:
            raise ConflictError(_NO_RECORD)
        spec = registry.spec(agent)
        known = {item.name for item in spec.inputs}
        if CHANGE_INPUT not in known:
            raise ConflictError(_STEPWISE)
        if missing := view.campaign.brief.missing():
            raise IncompleteBriefError(missing)
        check_brand(view.campaign, view.brand)
        old = {REVIEW_FEEDBACK_INPUT, PREVIOUS_DRAFT_INPUT, CHANGE_INPUT, "brand"}
        kept = {name: value for name, value in inputs.items() if name in known - old}
        kept["brief"] = _from_user(BRIEF_KIND, view.campaign.brief.brief())
        if view.brand is not None and "brand" in known:
            kept["brand"] = _from_user(BRAND_KIND, view.brand.profile)
        if "copy" in kept:
            for other in view.content:
                if other.item.kind == CORE_COPY_KIND:
                    kept["copy"] = other.version.artifact
        return _Writer(spec, kept)

    def _written_from(
        self, scope: Scope, content: Content
    ) -> tuple[str, dict[str, Artifact]] | None:
        """The agent of the last run that wrote this text, and the inputs it had."""
        for version in self._store.versions(scope, content.item):
            if version.run_id is None:
                continue
            try:
                record = self._runs.record(version.run_id, scope=scope)
            except RunStoreError:
                continue
            ref = record.definition.outputs.get(content.item.name) if record else None
            if record is None or ref is None or not ref.startswith("step:"):
                continue
            step = record.definition.step(ref.removeprefix("step:"))
            resolved = {name: record.resolve(source) for name, source in step.inputs.items()}
            return step.agent, {name: value for name, value in resolved.items() if value}
        return None

    # ------------------------------------------------------------------ #
    # Taking over
    # ------------------------------------------------------------------ #
    def _take_over_change(self, record: RunRecord, run: CampaignRun) -> None:
        """Add the changed text as a version, or let a person decide if the text moved on."""
        change = record.inputs[CHANGE_INPUT].as_model(TextChange)
        output = next(iter(record.outputs().values()), None)
        if record.status is not RunStatus.COMPLETED or output is None:
            return
        scope = record.scope
        item = self._store.item(scope, run.campaign_id, change.item_id)
        source = self._store.version(scope, item, change.version)
        before, after = source.artifact.data, output.data
        if without_computed(before) == without_computed(after):
            return
        if self._options.of_run(scope, record.run_id) is not None:
            return
        try:
            self._store.add_version(
                scope,
                item,
                changed_from(output, source),
                base=change.version,
                origin=VersionOrigin.REFINED,
                source=source,
                note=change.instruction,
                run_id=record.run_id,
                output=output,
                by="program",
            )
        except (ConflictError, CapacityError):
            options = TextOptions(options=[_changed_part(before, after, change.part)])
            self._options.add(
                scope,
                campaign_id=run.campaign_id,
                item_id=item.id,
                run_id=record.run_id,
                origin=VersionOrigin.REFINED,
                version=change.version,
                part=change.part,
                instruction=change.instruction,
                artifact=output.model_copy(
                    update={
                        "kind": OptionWriterAgent.spec.output_kind,
                        "claims": (),
                        "data": options.model_dump(mode="json"),
                    }
                ),
            )

    def _take_over_options(self, record: RunRecord, run: CampaignRun) -> None:
        request = record.inputs[OPTION_REQUEST_INPUT].as_model(OptionRequest)
        output = record.outputs().get("options")
        if record.status is not RunStatus.COMPLETED or output is None:
            return
        self._options.add(
            record.scope,
            campaign_id=run.campaign_id,
            item_id=request.item_id,
            run_id=record.run_id,
            origin=VersionOrigin.VARIATION,
            version=request.version,
            part=request.part,
            instruction=request.instruction,
            artifact=output,
        )

    # ------------------------------------------------------------------ #
    # Deciding
    # ------------------------------------------------------------------ #
    def pick(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        set_id: str,
        *,
        option: int,
        base: int,
    ) -> Content:
        """Make an option part of the text, as a new version on top of ``base``.

        Raises:
            ConflictError: if there is a newer version than ``base``, the options were used
                or dropped, or the part is not in the text any more.
            NotFoundError: if there is no such option.
        """
        item = self._store.item(scope, campaign_id, item_id)
        offer = self._options.get(scope, item_id, set_id)
        if offer.state is not ProposalState.OPEN:
            raise ConflictError("These options were used or dropped before.")
        choices = offer.options.options
        if not 0 <= option < len(choices):
            raise NotFoundError(f"There is no option {option}.")
        newest = self._store.version(scope, item)
        if newest.number != base:
            raise ConflictError(
                f"Version {newest.number} was saved after you opened version {base}. "
                "Look at it before you choose."
            )
        source = self._store.version(scope, item, offer.version)
        artifact = _with_option(newest, source.artifact.data, offer, choices[option])
        made = newest
        if artifact is not newest.artifact:
            changed = newest if offer.part else source
            made = self._store.add_version(
                scope,
                item,
                changed_from(artifact, changed),
                base=base,
                origin=offer.origin,
                source=changed,
                note=offer.instruction,
                run_id=offer.run_id,
                output=offer.artifact,
            )
        self._options.decide(scope, set_id, ProposalState.APPLIED, version=made.number)
        return self._campaigns.content(scope, campaign_id, item_id)

    def dismiss(self, scope: Scope, campaign_id: str, item_id: str, set_id: str) -> None:
        """Drop the options. The text stays as it is.

        Raises:
            ConflictError: if they were used or dropped before.
        """
        self._store.item(scope, campaign_id, item_id)
        self._options.get(scope, item_id, set_id)
        self._options.decide(scope, set_id, ProposalState.DISMISSED)


def located(old: Mapping[str, Any], part: str, new: Mapping[str, Any]) -> str | None:
    """Where ``part`` of ``old`` is in ``new`` (``None``: it is gone).

    Code sorts some lists, and a person can add or remove items, so the number of an item is
    not enough. The items are matched as in a comparison: by the text they have in common.
    """
    name, _, rest = part.partition(".")
    if not rest:
        return part if name in new or not part else None
    number, _, field = rest.partition(".")
    for before, after in pairs(old[name], new.get(name) or []):
        if before == int(number) and after is not None:
            return ".".join(filter(None, (name, str(after), field)))
    return None


def _changed_part(before: Mapping[str, Any], after: Mapping[str, Any], part: str) -> Any:
    """The part as the model wrote it. An item can be in another place now."""
    above, _, last = part.rpartition(".")
    if last.isdigit():
        old = [without_computed(item) for item in before[above]]
        for item in after[above]:
            if without_computed(item) not in old:
                return without_computed(item)
    return without_computed(part_at(after, part))


def _with_option(
    newest: ContentVersion, source: Mapping[str, Any], offer: OptionSet, option: Any
) -> Artifact:
    """The newest text with the option in it, written by the agent that wrote the option."""
    data = newest.artifact.data
    if not offer.part:
        changed = edited_artifact(newest.artifact, option)
    else:
        place = located(source, offer.part, data)
        if place is None:
            raise ConflictError("This part is not in the text any more. Ask for it again.")
        try:
            value = PartEdit(newest.artifact.kind, data, place).put(option)
        except ValueError as exc:
            raise ConflictError(f"The option does not fit the text any more: {exc}") from None
        changed = edited_artifact(newest.artifact, value.model_dump(mode="json"))
    if changed is newest.artifact:
        return changed
    language = changed.language if offer.part else offer.artifact.language
    return changed.model_copy(
        update={"produced_by": offer.artifact.produced_by, "language": language}
    )


def _content(view: CampaignView, item_id: str) -> Content:
    for content in view.content:
        if content.item.id == item_id:
            return content
    raise NotFoundError(f"Content {item_id!r} not found.")


def _check_part(content: Content, part: str) -> None:
    if part not in parts_of(content.item.kind, content.version.artifact.data):
        raise NotFoundError(f"This text has no part {part!r}.")


def _whole_refused(spec: AgentSpec, data: Mapping[str, Any]) -> str | None:
    room = spec.limits.max_tokens * _CHARS_PER_TOKEN
    return _TOO_LONG if len(as_json(data)) > room else None


def _from_user(kind: str, value: BaseModel) -> Artifact:
    return Artifact.from_model(kind, value, produced_by=ProducedBy(agent_id="user"))
