"""The next run of a campaign: what it takes over from the earlier ones (ADR-051).

The engine decides which finished steps still hold. This module gives it what a campaign
knows: its brief, its brand and its sources, its last runs, and the texts as people left them.
It also says which texts are behind, by the same measure: what the steps before a text read.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from ..core.registry import AgentRegistry
from ..domain.artifacts import Artifact
from ..domain.campaign import (
    BriefDraft,
    Campaign,
    ContentItem,
    ContentVersion,
    Setting,
    VersionOrigin,
    changed_settings,
)
from ..domain.campaign_sources import bundle_of
from ..domain.scope import Scope
from ..domain.sources import SOURCES_INPUT
from ..exceptions import ConfigurationError, ConflictError, NotFoundError, RunStoreError
from ..logging_config import get_logger
from ..orchestration.definition import WorkflowDefinition, parse_ref
from ..orchestration.reuse import Reuse, comparable
from ..orchestration.state import RunRecord
from ..storage import CampaignStore, SourceStore
from .brands import brand_of, check_brand, digests_of
from .runs import RunService

#: Every run holds what it took over, so the last one is enough for most changes. The ones
#: before it are for a person who goes back to an earlier brief.
EARLIER_RUNS = 10

_log = get_logger("campaigns")


@dataclass(frozen=True)
class Return:
    """A version of a text that is right again: the settings are as they were.

    It can be the newest version already, written for other settings: two runs make the same
    text when what its step reads says the same in both.
    """

    item: ContentItem
    version: ContentVersion
    #: The version that is the newest now.
    newest: int


#: Whether a version of a text is behind the settings of its campaign.
IsBehind = Callable[[ContentItem, ContentVersion], bool]


@dataclass(frozen=True)
class Draft:
    """A run as it would start now. Nothing has run and nothing is saved."""

    record: RunRecord
    #: What the run is started with. Only :meth:`EarlierRuns.draft` says which inputs a
    #: campaign has.
    inputs: Mapping[str, BaseModel | Artifact]
    #: The digest of the brand among them by its key, if there is one.
    brands: Mapping[str, str]
    reuse: Reuse | None
    returns: tuple[Return, ...]
    #: The names of the texts whose newest version is a person's.
    edited: frozenset[str]

    @property
    def changes_nothing(self) -> bool:
        return not self.returns and all(state.terminal for state in self.record.steps.values())


class EarlierRuns:
    def __init__(self, store: CampaignStore, sources: SourceStore, runs: RunService) -> None:
        self._store = store
        self._sources = sources
        self._runs = runs

    def draft(
        self,
        scope: Scope,
        campaign: Campaign,
        definition: WorkflowDefinition,
        *,
        behind: IsBehind,
        fresh: bool = False,
        only: str | None = None,
    ) -> Draft:
        """The next run. ``fresh``: nothing is taken over. ``only``: the name of one text.

        ``behind`` is the measure of the campaign's pages. A text that the run takes over is
        right for the settings of now, so the run also brings back one that they call outdated.

        Raises:
            NotFoundError: if the workflow has no text of that name.
            ConflictError: if the brief or the skipped steps leave that text out, or the
                brand of the campaign was deleted.
            ConfigurationError: if both are asked for.
        """
        if fresh and only is not None:
            raise ConfigurationError("Choose everything again or one text again, not both.")
        inputs: dict[str, BaseModel | Artifact] = {"brief": campaign.brief.brief()}
        brand = brand_of(self._runs.memory, scope, campaign)
        check_brand(campaign, brand)
        if brand is not None:
            inputs["brand"] = brand.profile
        sources = self._sources.all(scope, campaign.id)
        if sources and SOURCES_INPUT in definition.optional_inputs:
            inputs[SOURCES_INPUT] = bundle_of(sources)
        brands = digests_of(brand)
        engine = self._runs.engine
        step = None if only is None else _step_of(definition, only)
        history = [
            (item, self._store.versions(scope, item))
            for item, _ in self._store.items(scope, campaign.id)
        ]
        edited = frozenset(item.name for item, versions in history if _is_edited(versions))
        if fresh:
            record = engine.prepare(definition, inputs, scope=scope)
            return Draft(record, inputs, brands, None, (), edited)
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
        returns = tuple(_returns(record, history, used, behind))
        return Draft(record, inputs, brands, reuse, returns, edited)

    def bring_back(self, scope: Scope, returns: Iterable[Return], run_id: str) -> None:
        """Make each text the newest version again, on behalf of the run that needs it.

        The new version is right for what that run was started with, like a text that it writes.
        """
        run = self._store.run(scope, run_id)
        for text in returns:
            try:
                self._store.add_version(
                    scope,
                    text.item,
                    text.version.artifact,
                    base=text.newest,
                    origin=VersionOrigin.RESTORED,
                    source=text.version,
                    settings=run.brief_digest if run is not None else None,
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
    """Whether the newest version is not, word for word, what a run wrote or a copy brought."""
    given = (VersionOrigin.GENERATED, VersionOrigin.COPIED)
    return versions[0].artifact.id not in {v.artifact.id for v in versions if v.origin in given}


def _returns(
    record: RunRecord,
    history: Iterable[tuple[ContentItem, Sequence[ContentVersion]]],
    used: set[str],
    behind: IsBehind,
) -> Iterable[Return]:
    """The taken-over texts of the ``used`` steps that are not the newest version any more, or
    are it for other settings."""
    outputs = record.outputs()
    for item, versions in history:
        artifact = outputs.get(item.name)
        if artifact is None or artifact.kind != item.kind:
            continue
        step = record.output_step(item.name)
        if step is None or step.step_id not in used:
            continue
        newest = versions[0]
        if newest.artifact.id == artifact.id and not behind(item, newest):
            continue
        source = next((v for v in versions if v.artifact.id == artifact.id), None)
        if source is not None:
            yield Return(item, source, newest.number)


# --------------------------------------------------------------------------- #
# Which texts are behind the settings of the campaign
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Behind:
    """What a text depends on, through every step before it."""

    #: The fields of the brief.
    brief: frozenset[str] = frozenset()
    brand: bool = False
    sources: bool = False


def what_is_behind(definition: WorkflowDefinition, registry: AgentRegistry) -> dict[str, Behind]:
    """For each output of a workflow, what it depends on."""
    steps = what_is_behind_steps(definition, registry)
    return {
        name: steps[source]
        for name, (kind, source) in ((n, parse_ref(r)) for n, r in definition.outputs.items())
        if kind == "step"
    }


def what_is_behind_steps(
    definition: WorkflowDefinition, registry: AgentRegistry
) -> dict[str, Behind]:
    """The same for each step."""
    found: dict[str, Behind] = {}
    for step_id in definition.topological_order():
        step = definition.step(step_id)
        declared = {item.name: item.fields for item in registry.spec(step.agent).inputs}
        fields: set[str] = set()
        brand = sources = False
        for name, ref in step.inputs.items():
            kind, source = parse_ref(ref)
            if kind == "step":
                fields |= found[source].brief
                brand = brand or found[source].brand
                sources = sources or found[source].sources
            elif source == "brief":
                read = declared.get(name)
                fields |= set(BriefDraft.model_fields if read is None else read)
            elif source == "brand":
                brand = True
            elif source == SOURCES_INPUT:
                sources = True
        found[step_id] = Behind(frozenset(fields), brand, sources)
    return found


def outdated_by(
    campaign: Campaign,
    right_for: Sequence[str],
    brands: Mapping[str, str],
    behind: Behind | None,
    briefs: Mapping[str, BriefDraft],
) -> tuple[Setting, ...]:
    """What has changed since a text was written, and makes a new run write it again.

    ``right_for`` has the settings digest of the run that wrote the text and, if a person
    approved it later, the one of that moment (ADR-049). One that still holds is enough.
    ``briefs`` has the briefs by those digests. The brief counts field by field, the brand and
    the sources each as a whole, and none where nothing before the text reads it. Without the
    old brief, or without ``behind``, every change counts.
    """
    changed: tuple[Setting, ...] = ()
    for settings in right_for:
        changed = changed_settings(settings, campaign.settings_digest(brands))
        if behind is not None:
            counts: dict[Setting, bool] = {
                "brief": _differ(briefs.get(settings), campaign.brief, behind.brief),
                "brand": behind.brand,
                "sources": behind.sources,
            }
            changed = tuple(setting for setting in changed if counts[setting])
        if not changed:
            break
    return changed


def _differ(old: BriefDraft | None, new: BriefDraft, fields: Iterable[str]) -> bool:
    return old is None or any(
        comparable(name, getattr(old, name)) != comparable(name, getattr(new, name))
        for name in fields
    )
