"""The fact sheet of a campaign, and the texts that still have an older value (ADR-048).

Replacing a value writes a new version of a text without a model. Only one text changes at a
time, so a text that somebody edited meanwhile gives a conflict of its own. The brief can have
an older value too, and a new run would bring it back into every text.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from ..domain.campaign import BriefDraft, Campaign, VersionOrigin
from ..domain.facts import Fact, FactDraft
from ..domain.scope import Scope
from ..evaluation.facts import BRIEF_FIELDS, Known, OldValue, value_problem
from ..evaluation.figures import find_figures, find_quantities
from ..evaluation.placeholders import find_placeholders
from ..evaluation.properties import find_properties
from ..exceptions import ConflictError, EditProblem, InvalidEditError
from .campaigns import CampaignService, Content
from .reviews import ReviewService, published

_NOTE_LIMIT = 500


@dataclass(frozen=True)
class OldText:
    """A text that still has an older value of a fact."""

    item_id: str
    title: str
    version: int
    places: tuple[OldValue, ...]


@dataclass(frozen=True)
class OldBrief:
    """The brief, if it still has an older value of a fact."""

    #: The revision of the campaign that the places were read from.
    revision: int
    places: tuple[OldValue, ...]


@dataclass(frozen=True)
class FactLine:
    fact: Fact
    old: tuple[OldText, ...]
    brief: OldBrief | None = None


@dataclass(frozen=True)
class GivenFigure:
    """A figure of the brief or a date of the campaign. It backs a text like a fact."""

    known: Known
    #: The fact that has a newer value. Then the brief is out of date.
    replaced_by: Fact | None


@dataclass(frozen=True)
class FactsView:
    lines: tuple[FactLine, ...]
    #: Without what the fact sheet says itself.
    given: tuple[GivenFigure, ...]


class FactService:
    def __init__(self, campaigns: CampaignService, reviews: ReviewService) -> None:
        self._campaigns = campaigns
        self._facts = reviews.facts
        self._reviews = reviews.reviews

    def view(self, scope: Scope, campaign_id: str) -> FactsView:
        """The fact sheet, and for each fact what still has an older value of it."""
        view = self._campaigns.view(scope, campaign_id)
        texts = [content for content in view.content if published(content.item)]
        sheet = view.review.sheet
        brief = _described(view.campaign.brief)
        lines = []
        for fact in sheet.facts:
            found = [(text, _old_values(text, fact)) for text in texts]
            old = [
                OldText(text.item.id, text.title, text.version.number, places)
                for text, places in found
                if places
            ]
            places = tuple(sheet.old_values(brief, fact))
            old_brief = OldBrief(view.campaign.revision, places) if places else None
            lines.append(FactLine(fact, tuple(old), old_brief))
        given = [
            GivenFigure(known, sheet.replaced(known))
            for known in sheet.given
            if not sheet.states(known)
        ]
        return FactsView(tuple(lines), tuple(given))

    # ------------------------------------------------------------------ #
    # The sheet
    # ------------------------------------------------------------------ #
    def add(
        self, scope: Scope, campaign_id: str, draft: FactDraft, *, replaces: str | None = None
    ) -> Fact:
        """Add a fact. With ``replaces``, the texts are searched for this older value.

        Raises:
            InvalidEditError: if a value cannot be read as what it is said to be.
        """
        _check_value(draft)
        if replaces is not None and (problem := value_problem(draft.kind, replaces)):
            raise InvalidEditError([f"replaces: {problem}"])
        return self._facts.add(scope, campaign_id, draft, replaces=replaces)

    def update(
        self, scope: Scope, campaign_id: str, fact_id: str, draft: FactDraft, *, revision: int
    ) -> Fact:
        """
        Raises:
            ConflictError: if the fact was changed after ``revision``.
            InvalidEditError: if the value cannot be read as what it is said to be.
        """
        _check_value(draft)
        return self._facts.update(scope, campaign_id, fact_id, draft, revision=revision)

    def remove(self, scope: Scope, campaign_id: str, fact_id: str, *, revision: int) -> None:
        self._facts.remove(scope, campaign_id, fact_id, revision=revision)

    def replace(
        self,
        scope: Scope,
        campaign_id: str,
        fact_id: str,
        *,
        revision: int,
        item_id: str,
        base: int,
    ) -> Content:
        """Put the value of a fact in place of its older ones in one text, as a new version.

        Raises:
            ConflictError: if the fact or the text changed, or nothing can be replaced.
            InvalidEditError: if the text does not fit its limits with the new value.
        """
        fact = self._current(scope, campaign_id, fact_id, revision)
        text = self._campaigns.content(scope, campaign_id, item_id)
        found = [place for place in _old_values(text, fact) if place.replacement is not None]
        if text.newest == base and not found:
            raise ConflictError(
                f"This text has no older value of {fact.label!r} that can be replaced."
            )
        quotes = ", ".join(dict.fromkeys(place.quote for place in found))
        return self._campaigns.edit(
            scope,
            campaign_id,
            item_id,
            base=base,
            data=text.review.sheet.corrected(text.version.artifact.data, fact, _keys(text)),
            note=f"{fact.label}: {quotes} is now {fact.value}"[:_NOTE_LIMIT],
            origin=VersionOrigin.CORRECTED,
        )

    def replace_in_brief(
        self,
        scope: Scope,
        campaign_id: str,
        fact_id: str,
        *,
        revision: int,
        campaign_revision: int,
    ) -> Campaign:
        """Put the value of a fact in place of its older ones in the brief.

        This is a change of the brief like any other: it is in the log, and texts that depend
        on the field are ``outdated`` until they are approved again. That no older value is
        left in a text does not say that it fits the new brief.

        Raises:
            ConflictError: if the fact or the campaign changed, or nothing can be replaced.
            InvalidEditError: if the brief does not fit its limits with the new value.
        """
        fact = self._current(scope, campaign_id, fact_id, revision)
        view = self._campaigns.view(scope, campaign_id)
        campaign, before = view.campaign, _described(view.campaign.brief)
        after = view.review.sheet.corrected(before, fact)
        if campaign.revision == campaign_revision and after == before:
            raise ConflictError(
                f"The brief has no older value of {fact.label!r} that can be replaced."
            )
        try:
            brief = BriefDraft.model_validate({**campaign.brief.model_dump(), **after})
        except ValidationError as exc:
            problems = [EditProblem(str(e["loc"][0]), e["msg"]) for e in exc.errors()]
            raise InvalidEditError(problems) from None
        return self._campaigns.update(scope, campaign_id, revision=campaign_revision, brief=brief)

    def _current(self, scope: Scope, campaign_id: str, fact_id: str, revision: int) -> Fact:
        fact = self._facts.get(scope, campaign_id, fact_id)
        if fact.revision != revision:
            raise ConflictError(
                f"The fact {fact.label!r} was changed after you opened it. It is now "
                f"{fact.value!r}. Nothing was replaced."
            )
        return fact

    # ------------------------------------------------------------------ #
    # Marking a note as right
    # ------------------------------------------------------------------ #
    def accept(self, scope: Scope, campaign_id: str, item_id: str, quote: str) -> Content:
        """Mark a figure or an absolute property as right in one text, or a field in brackets in
        the whole campaign.

        A figure can be right in one text and wrong in the next. A merge field is a matter of
        the tool that sends the texts, so it is the same everywhere.
        """
        words = [found for found in find_properties(quote) if found.quote == quote]
        figures = [] if words else find_figures(quote) or find_quantities(quote)
        fields = [gap.key for gap in find_placeholders(quote) if gap.field]
        keys = [*(found.key for found in words), *(figure.key for figure in figures), *fields]
        if len(keys) != 1:
            raise InvalidEditError(["quote: This is no figure, no absolute property and no field."])
        self._campaigns.content(scope, campaign_id, item_id)  # the text is the caller's
        (key,) = keys
        where = None if fields else item_id
        self._reviews.accept(scope, campaign_id, where, key=key, quote=quote)
        return self._campaigns.content(scope, campaign_id, item_id)

    def undo(self, scope: Scope, campaign_id: str, item_id: str, accepted_id: str) -> Content:
        """Take a mark back, so that the note is shown again."""
        self._campaigns.content(scope, campaign_id, item_id)
        self._reviews.undo(scope, campaign_id, accepted_id)
        return self._campaigns.content(scope, campaign_id, item_id)


def _described(brief: BriefDraft) -> dict[str, str]:
    """The fields of the brief whose figures count as facts."""
    return {name: getattr(brief, name) for name in BRIEF_FIELDS}


def _keys(text: Content) -> set[str]:
    return {note.key for note in text.review.accepted_in(text.item)}


def _old_values(text: Content, fact: Fact) -> tuple[OldValue, ...]:
    if not published(text.item):
        return ()
    data = text.version.artifact.data
    return tuple(text.review.sheet.old_values(data, fact, _keys(text)))


def _check_value(draft: FactDraft) -> None:
    if problem := value_problem(draft.kind, draft.value):
        raise InvalidEditError([f"value: {problem}"])
