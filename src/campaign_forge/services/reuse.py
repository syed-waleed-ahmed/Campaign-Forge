"""The next run of a campaign: what it takes over from the earlier ones (ADR-051).

The engine decides which finished steps still hold. This module gives it what a campaign
knows: its last runs, the texts as people left them, and which fields of the brief each
text depends on.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from ..core.registry import AgentRegistry
from ..domain.artifacts import Artifact
from ..domain.campaign import (
    BriefDraft,
    Campaign,
    ContentItem,
    ContentVersion,
    VersionOrigin,
)
from ..domain.scope import Scope
from ..exceptions import ConfigurationError, ConflictError, NotFoundError, RunStoreError
from ..logging_config import get_logger
from ..orchestration.definition import WorkflowDefinition, parse_ref
from ..orchestration.reuse import Reuse, comparable
from ..orchestration.state import RunRecord
from ..storage import CampaignStore
from .runs import RunService

#: Every run holds what it took over, so the last one is enough for most changes. The ones
#: before it are for a person who goes back to an earlier brief.
EARLIER_RUNS = 10

_log = get_logger("campaigns")


@dataclass(frozen=True)
class Return:
    """An older version of a text that is right again, because the brief went back to it."""

    item: ContentItem
    version: ContentVersion
    #: The version that is the newest now.
    newest: int


@dataclass(frozen=True)
class Draft:
    """A run as it would start now. Nothing has run and nothing is saved."""

    record: RunRecord
    #: What the run is started with. The only place that says which inputs a campaign has.
    inputs: Mapping[str, BaseModel | Artifact]
    reuse: Reuse | None
    returns: tuple[Return, ...]
    #: The names of the texts whose newest version is a person's.
    edited: frozenset[str]

    @property
    def changes_nothing(self) -> bool:
        return not self.returns and all(state.terminal for state in self.record.steps.values())


class EarlierRuns:
    def __init__(self, store: CampaignStore, runs: RunService) -> None:
        self._store = store
        self._runs = runs

    def draft(
        self,
        scope: Scope,
        campaign: Campaign,
        definition: WorkflowDefinition,
        *,
        fresh: bool = False,
        only: str | None = None,
    ) -> Draft:
        """The next run. ``fresh``: nothing is taken over. ``only``: the name of one text.

        Raises:
            NotFoundError: if the workflow has no text of that name.
            ConflictError: if the brief or the skipped steps leave that text out.
            ConfigurationError: if both are asked for.
        """
        if fresh and only is not None:
            raise ConfigurationError("Choose everything again or one text again, not both.")
        inputs: dict[str, BaseModel | Artifact] = {"brief": campaign.brief.brief()}
        engine = self._runs.engine
        step = None if only is None else _step_of(definition, only)
        history = [
            (item, self._store.versions(scope, item))
            for item, _ in self._store.items(scope, campaign.id)
        ]
        edited = frozenset(item.name for item, versions in history if _is_edited(versions))
        if fresh:
            record = engine.prepare(definition, inputs, scope=scope)
            return Draft(record, inputs, None, (), edited)
        texts = _as_people_left_them(versions for _, versions in history)
        reuse = Reuse.of(self._records(scope, campaign.id), edits=texts, only=step)
        record = engine.prepare(definition, inputs, scope=scope, reuse=reuse)
        used = set(definition.step_ids())
        if step is not None:
            if record.steps[step].terminal:
                raise ConflictError(
                    "The campaign does not write this text now, because of its channels or "
                    "the steps you skip."
                )
            used = definition.ancestors({step})
        return Draft(record, inputs, reuse, tuple(_returns(record, history, used)), edited)

    def bring_back(self, scope: Scope, returns: Iterable[Return], run_id: str) -> None:
        """Make each text the newest version again, on behalf of the run that needs it."""
        for text in returns:
            try:
                self._store.add_version(
                    scope,
                    text.item,
                    text.version.artifact,
                    base=text.newest,
                    origin=VersionOrigin.RESTORED,
                    source=text.version,
                    run_id=run_id,
                    by="program",
                )
            except ConflictError:  # a person was faster, and their version stays the newest
                _log.info("a newer version of %s was kept", text.item.name)

    def _records(self, scope: Scope, campaign_id: str) -> list[RunRecord]:
        records = []
        # A run for one text holds no step of the workflow. Its result is a version of the
        # text by now, and comes in with ``edits`` like one that a person wrote (ADR-061).
        for run in self._store.runs(scope, campaign_id, limit=EARLIER_RUNS, one_text=False):
            try:
                record = self._runs.record(run.run_id, scope=scope)
            except RunStoreError as exc:  # its steps run again; the plan says so
                _log.warning("nothing is taken over from run %s: %s", run.run_id, exc)
                continue
            if record is not None:
                records.append(record)
        return records


def _step_of(definition: WorkflowDefinition, text: str) -> str:
    kind, name = parse_ref(definition.outputs.get(text, "input:none"))
    if kind != "step":
        raise NotFoundError(f"This campaign has no text {text!r}.")
    return name


def _as_people_left_them(histories: Iterable[Sequence[ContentVersion]]) -> dict[str, Artifact]:
    """For each text that a run wrote, by its id, the last version a person made of it.

    A run that brings back an old version (:class:`Return`) continues the story of that one.
    """
    texts: dict[str, Artifact] = {}
    for versions in histories:
        written: dict[int, str] = {}  # the text of a run that each version comes from
        origin = ""
        for version in sorted(versions, key=lambda v: v.number):
            if version.origin is VersionOrigin.GENERATED:
                origin = version.artifact.id
            elif version.run_id is not None and version.restored_from is not None:
                origin = written[version.restored_from]
            written[version.number] = origin
            texts[origin] = version.artifact
    return texts


def _is_edited(versions: Sequence[ContentVersion]) -> bool:
    """Whether the newest version is not, word for word, what a run wrote."""
    generated = {v.artifact.id for v in versions if v.origin is VersionOrigin.GENERATED}
    return versions[0].artifact.id not in generated


def _returns(
    record: RunRecord,
    history: Iterable[tuple[ContentItem, Sequence[ContentVersion]]],
    used: set[str],
) -> Iterable[Return]:
    """The taken-over texts of the ``used`` steps that are not the newest version any more."""
    outputs = record.outputs()
    for item, versions in history:
        artifact = outputs.get(item.name)
        if artifact is None or artifact.kind != item.kind:
            continue
        step = record.output_step(item.name)
        if step is None or step.step_id not in used:
            continue
        newest = versions[0]
        if newest.artifact.id == artifact.id:
            continue
        source = next((v for v in versions if v.artifact.id == artifact.id), None)
        if source is not None:
            yield Return(item, source, newest.number)


# --------------------------------------------------------------------------- #
# Which texts are behind the brief
# --------------------------------------------------------------------------- #
def fields_behind(definition: WorkflowDefinition, registry: AgentRegistry) -> dict[str, set[str]]:
    """For each output, the fields of the brief that it depends on, through every step."""
    fields = fields_behind_steps(definition, registry)
    return {
        name: fields[source]
        for name, (kind, source) in ((n, parse_ref(r)) for n, r in definition.outputs.items())
        if kind == "step"
    }


def fields_behind_steps(
    definition: WorkflowDefinition, registry: AgentRegistry
) -> dict[str, set[str]]:
    """The same for each step."""
    fields: dict[str, set[str]] = {}
    for step_id in definition.topological_order():
        step = definition.step(step_id)
        declared = {item.name: item.fields for item in registry.spec(step.agent).inputs}
        fields[step_id] = set()
        for name, ref in step.inputs.items():
            kind, source = parse_ref(ref)
            if kind == "step":
                fields[step_id] |= fields[source]
            elif source == "brief":
                read = declared.get(name)
                fields[step_id] |= set(BriefDraft.model_fields if read is None else read)
    return fields


def is_outdated(
    campaign: Campaign,
    written_from: str,
    fields: set[str] | None,
    briefs: Mapping[str, BriefDraft],
) -> bool:
    """Whether the brief has changed in a field that a text depends on.

    ``written_from`` is the digest of the brief the text answers. Without that brief, or
    without ``fields``, any change counts.
    """
    if written_from == campaign.brief.digest():
        return False
    old = briefs.get(written_from)
    if old is None or fields is None:
        return True
    return any(
        comparable(name, getattr(old, name)) != comparable(name, getattr(campaign.brief, name))
        for name in fields
    )
