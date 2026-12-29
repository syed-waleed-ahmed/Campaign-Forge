"""What a person's edits and approvals say about the agents, the critic and a brand (ADR-067).

Everything is computed from the saved versions when it is asked for, by code. No model is
called, nothing changes by itself, and no text is copied anywhere.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field

from ..agents.fields import content_text
from ..agents.schemas import CONTENT_KINDS
from ..core.registry import AgentRegistry
from ..domain.artifacts import Artifact
from ..domain.campaign import VersionOrigin
from ..domain.scope import Scope
from ..exceptions import ConflictError, NotFoundError
from ..storage import CampaignStore
from ..storage.learning import (
    CriticVerdict,
    LearningStore,
    TextHistory,
    VersionNote,
    phrase_hash,
)
from .brands import BrandService
from .campaigns import TITLES
from .kept import Kept, compare_words, corrections
from .phrases import MIN_TEXTS, Edited, Suggestion, phrase_of, suggestions

#: No share and no verdict below this. ADR-067 has the reason.
MIN_SAMPLE = 10
#: The newest texts count. Older ones say little about the agents of today.
MAX_TEXTS = 200
#: A person who changes at most every tenth word agrees with the text.
SMALL_CHANGE = 0.9
#: The ``agent_id`` of a text that a person changed while its run waited.
_HUMAN = "human"
_BY_PERSON = frozenset({VersionOrigin.EDITED, VersionOrigin.CORRECTED})


@dataclass
class WritingRow:
    """What is left of the texts of one agent and prompt version."""

    agent_id: str
    agent: str
    prompt_version: str
    models: set[str] = field(default_factory=set)
    #: Approved texts, and those of them in which no word was changed.
    approved: int = 0
    unchanged: int = 0
    #: Texts that nobody approved and that a person had written again.
    again: int = 0
    words: int = 0
    kept: int = 0

    @property
    def share(self) -> float | None:
        """The share of the words that was kept. ``None``: not enough texts yet."""
        return self.kept / self.words if self.approved >= MIN_SAMPLE and self.words else None


@dataclass
class CriticRow:
    """What the critic said of one kind of text, and what a person did with it."""

    kind: str
    title: str
    passed_kept: int = 0
    passed_changed: int = 0
    failed_kept: int = 0
    failed_changed: int = 0

    @property
    def texts(self) -> int:
        return self.passed_kept + self.passed_changed + self.failed_kept + self.failed_changed

    @property
    def disagreements(self) -> int:
        return self.passed_changed + self.failed_kept

    @property
    def often(self) -> bool | None:
        """Whether they disagree on more texts than not. ``None``: not enough texts yet."""
        return self.disagreements * 2 > self.texts if self.texts >= MIN_SAMPLE else None


@dataclass(frozen=True)
class LearningReport:
    writing: tuple[WritingRow, ...]
    critic: tuple[CriticRow, ...]


@dataclass(frozen=True)
class Example:
    """Where a phrase was taken out: the version of the agent, and the approved one."""

    campaign_id: str
    campaign: str
    item_id: str
    title: str
    generated: int
    approved: int


@dataclass(frozen=True)
class BrandSuggestion:
    term: str
    texts: int
    seen_in: int
    campaigns: int
    examples: tuple[Example, ...]


@dataclass(frozen=True)
class BrandSuggestions:
    #: How many approved texts of the brand a person has edited, of those needed.
    edited: int
    needed: int
    suggestions: tuple[BrandSuggestion, ...]


@dataclass(frozen=True)
class Outcome:
    """A text that an agent wrote and that a person has decided about."""

    history: TextHistory
    generated: VersionNote
    #: ``None``: nobody approved it, and it was written again.
    approved: VersionNote | None
    #: The versions from the generated to the approved one, each made from the one before.
    path: tuple[VersionNote, ...]


def outcomes(history: TextHistory) -> Iterator[Outcome]:
    """What a person decided about each text that an agent wrote.

    A text without a decision is left out: it may still be approved. A copy of a text from
    another campaign has no beginning here, so it is left out too.
    """
    versions = {version.number: version for version in history.versions}
    paths: dict[int, tuple[VersionNote, ...]] = {}
    for number, version in sorted(versions.items()):
        if version.origin is VersionOrigin.GENERATED:
            paths[number] = (version,)
        elif version.origin is VersionOrigin.RESTORED:
            # The same words as before, so it continues the story of that version.
            paths[number] = paths.get(version.restored_from or 0, ())
        elif before := paths.get(number - 1):
            paths[number] = (*before, version)
    approved: dict[int, int] = {}
    for number, path in paths.items():
        if path and versions[number].approved:
            approved[path[0].number] = number
    for version in history.versions:
        if version.origin is not VersionOrigin.GENERATED:
            continue
        last = approved.get(version.number)
        if last is not None:
            yield Outcome(history, version, versions[last], paths[last])
        elif version.request_key is not None and any(
            later.number > version.number
            and later.origin is VersionOrigin.GENERATED
            and later.request_key == version.request_key
            for later in history.versions
        ):
            yield Outcome(history, version, None, ())


class LearningService:
    def __init__(
        self,
        store: LearningStore,
        registry: AgentRegistry,
        brands: BrandService,
        campaigns: CampaignStore,
        *,
        simulated: Callable[[], bool],
    ) -> None:
        self._store = store
        self._registry = registry
        self._brands = brands
        self._campaigns = campaigns
        self._simulated = simulated

    def report(self, scope: Scope) -> LearningReport:
        """How much of the generated texts was kept, and how often the critic was right."""
        writing: dict[tuple[str, str], WritingRow] = {}
        critic: dict[str, CriticRow] = {}
        for outcome, artifacts in self._decided(scope):
            by = artifacts[outcome.generated.number].produced_by
            row = writing.setdefault(
                (by.agent_id, by.prompt_version),
                WritingRow(by.agent_id, self._name(by.agent_id), by.prompt_version),
            )
            if by.model:
                row.models.add(by.model)
            kept = _kept(outcome, artifacts)
            if kept is None:
                row.again += 1
            else:
                row.approved += 1
                row.unchanged += kept.unchanged
                row.words += kept.words
                row.kept += kept.kept
            verdict = outcome.generated.verdict
            if verdict is not None and self._judges_today(verdict):
                kind = outcome.history.kind
                _count(critic.setdefault(kind, CriticRow(kind, TITLES[kind])), verdict, kept)
        return LearningReport(
            tuple(sorted(writing.values(), key=_newest_prompt_first)),
            tuple(sorted(critic.values(), key=lambda row: row.title)),
        )

    # ------------------------------------------------------------------ #
    # Suggestions for a brand
    # ------------------------------------------------------------------ #
    def suggestions(self, scope: Scope, brand_id: str) -> BrandSuggestions:
        """The words that a person keeps taking out of the texts of a brand.

        Raises:
            NotFoundError: if the caller has no such brand.
        """
        profile = self._brands.get(scope, brand_id).brand.profile
        campaigns = self._campaigns.of_brand(scope, brand_id)
        texts, titles = [], {}
        for outcome, artifacts in self._decided(scope, campaigns=campaigns):
            kept = _kept(outcome, artifacts)
            if kept is None or outcome.approved is None:
                continue
            campaign = campaigns[outcome.history.campaign_id]
            titles[outcome.history.item_id] = (campaign.name, TITLES[outcome.history.kind])
            texts.append(
                Edited(
                    campaign_id=campaign.id,
                    item_id=outcome.history.item_id,
                    generated=outcome.generated.number,
                    approved=outcome.approved.number,
                    kept=kept,
                    by_hand=all(step.origin in _BY_PERSON for step in outcome.path[1:]),
                    before=content_text(artifacts[outcome.generated.number].data),
                    after=content_text(artifacts[outcome.approved.number].data),
                    asked_for=f"{profile.name}\n{content_text(campaign.brief.model_dump())}",
                )
            )
        answered = self._store.answered(scope, brand_id)
        found = suggestions(
            texts,
            known=[*profile.banned_terms, *profile.preferred_terms],
            answered=lambda phrase: phrase_hash(phrase) in answered,
        )
        return BrandSuggestions(
            edited=sum(bool(text.by_hand and text.kept.removed) for text in texts),
            needed=MIN_TEXTS,
            suggestions=tuple(_with_places(suggestion, titles) for suggestion in found),
        )

    def answer(self, scope: Scope, brand_id: str, term: str, *, accept: bool) -> BrandSuggestions:
        """Ban a suggested word, or reject the suggestion. Neither is suggested again.

        Raises:
            ConflictError: if this is not suggested (any more), or somebody else has banned the
                word at the moment it was rejected.
            NotFoundError: if the caller has no such brand.
            InvalidEditError: if the brand has no room for another banned word.
        """
        phrase = phrase_of(term)
        now = {phrase_of(s.term): s.term for s in self.suggestions(scope, brand_id).suggestions}
        if phrase not in now:
            raise ConflictError(f"{term!r} is not suggested any more. Load the page again.")
        if accept:
            self._brands.ban_term(scope, brand_id, now[phrase])
        self._store.answer(scope, brand_id, phrase)
        try:
            banned = self._brands.get(scope, brand_id).brand.profile.banned_terms
        except NotFoundError:  # deleted meanwhile, and the next brand has the same key
            self._store.forget(scope, brand_id)
            raise
        if not accept and phrase in map(phrase_of, banned):
            raise ConflictError(f"{term!r} was banned by somebody else. Load the page again.")
        return self.suggestions(scope, brand_id)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _decided(
        self, scope: Scope, *, campaigns: Collection[str] | None = None
    ) -> Iterator[tuple[Outcome, dict[int, Artifact]]]:
        """The texts that a person decided about, each with the versions to compare.

        Texts of the offline demo count only in the offline demo. A text that a person changed
        before its run went on is not what the agent wrote.
        """
        simulated = self._simulated()
        for history in self._store.histories(
            scope, CONTENT_KINDS, limit=MAX_TEXTS, campaigns=campaigns
        ):
            decided = [o for o in outcomes(history) if o.generated.simulated == simulated]
            needed = {number for outcome in decided for number in _needed(outcome)}
            artifacts = self._store.artifacts(scope, history.item_id, needed) if needed else {}
            for outcome in decided:
                if artifacts[outcome.generated.number].produced_by.agent_id != _HUMAN:
                    yield outcome, artifacts

    def _name(self, agent_id: str) -> str:
        """The agent of an old text may come from a plugin that is gone."""
        return self._registry.spec(agent_id).name if agent_id in self._registry else agent_id

    def _judges_today(self, verdict: CriticVerdict) -> bool:
        """Whether the critic still has the prompt that it judged with."""
        critic, _, prompt_version = verdict.critic.rpartition("@")
        return (
            critic in self._registry
            and self._registry.spec(critic).prompt_version == prompt_version
        )


def _needed(outcome: Outcome) -> Iterable[int]:
    yield outcome.generated.number
    if outcome.approved is not None:
        yield outcome.approved.number
    for before, after in _corrected(outcome):
        yield before
        yield after


def _corrected(outcome: Outcome) -> Iterator[tuple[int, int]]:
    """The numbers of the versions before and after each correction from the fact sheet."""
    for before, after in zip(outcome.path[:-1], outcome.path[1:], strict=True):
        if after.origin is VersionOrigin.CORRECTED:
            yield before.number, after.number


def _kept(outcome: Outcome, artifacts: dict[int, Artifact]) -> Kept | None:
    """What is left in the approved version. ``None``: nobody approved it."""
    if outcome.approved is None:
        return None
    return compare_words(
        artifacts[outcome.generated.number].data,
        artifacts[outcome.approved.number].data,
        corrections((artifacts[a].data, artifacts[b].data) for a, b in _corrected(outcome)),
    )


def _count(row: CriticRow, verdict: CriticVerdict, kept: Kept | None) -> None:
    fine = kept is not None and kept.alike >= SMALL_CHANGE
    if verdict.passed:
        row.passed_kept += fine
        row.passed_changed += not fine
    else:
        row.failed_kept += fine
        row.failed_changed += not fine


def _newest_prompt_first(row: WritingRow) -> tuple[str, int, str]:
    version = row.prompt_version
    return row.agent.casefold(), -int(version) if version.isdecimal() else 0, version


def _with_places(suggestion: Suggestion, titles: dict[str, tuple[str, str]]) -> BrandSuggestion:
    return BrandSuggestion(
        suggestion.term,
        suggestion.texts,
        suggestion.seen_in,
        suggestion.campaigns,
        tuple(
            Example(
                text.campaign_id,
                titles[text.item_id][0],
                text.item_id,
                titles[text.item_id][1],
                text.generated,
                text.approved,
            )
            for text in suggestion.examples
        ),
    )
