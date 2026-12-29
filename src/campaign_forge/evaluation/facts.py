"""Compares the figures in a text with the fact sheet of its campaign (ADR-048).

A figure is backed when a fact, the brief or the dates of the campaign have the same value.
What it is about is not read: with "20%" in the fact sheet, every "20%" is backed. A figure
that is not backed may still be true, so all of this is advice. Absolute properties such as
"leak-proof" are compared in the same way, word by word.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ..agents.fields import content_fields
from ..domain.campaign import BriefDraft, CampaignDates
from ..domain.facts import Fact, FactKind
from ..domain.notes import TextNote
from .figures import Figure, agrees, find_figures, find_quantities, read_value, written
from .properties import Property, not_given
from .rewrite import Change, rewritten

#: The fields of the brief whose figures the texts may state: what is sold, and what the texts
#: must say. The goal is not among them: "sell 500 bottles by June" is nobody's fact yet.
BRIEF_FIELDS = ("product_name", "product_description", "target_audience", "key_messages")
#: Fields of a deliverable that nobody publishes, and hashtags, which are no sentences.
_NOT_PUBLISHED = frozenset({"purpose", "source", "target_keyword", "hashtags"})
#: How much of the text around an old value is shown.
_CONTEXT = 40

_NAMES = {
    FactKind.PRICE: ("price", "prices"),
    FactKind.PERCENTAGE: ("percentage", "percentages"),
    FactKind.RATING: ("rating", "ratings"),
    FactKind.DATE: ("date", "dates"),
    FactKind.NUMBER: ("number", "numbers"),
}
_ASK_FOR = {
    FactKind.PRICE: "Write one price with its currency, such as 29 EUR.",
    FactKind.PERCENTAGE: "Write one percentage, such as 20%.",
    FactKind.RATING: "Write one rating, such as 4.8/5.",
    FactKind.DATE: "Write one date, such as 1 March 2027.",
    FactKind.NUMBER: "Write one number and what it counts, such as 48,000 riders or 24 hours.",
}


def published_fields(data: Mapping[str, Any]) -> Iterator[tuple[str, str]]:
    """The texts of a deliverable that people will read, each with its place.

    Also the idea for a picture, unlike ``agents.fields.fields_for_readers``: an old price in it
    ends up in the picture.
    """
    for path, text in content_fields(data):
        if not _NOT_PUBLISHED.intersection(path.split(".")):
            yield path, text


def value_problem(kind: FactKind, value: str) -> str | None:
    """Why ``value`` cannot be compared with a text, or ``None`` if it can."""
    if kind is FactKind.CLAIM:
        return None
    figures = read_value(kind, value)
    if len(figures) != 1 or (kind is FactKind.PRICE and len(figures[0].unit) > 20):
        return _ASK_FOR[kind]
    if any(len(part.readings) > 1 for part in figures[0].parts):
        return f"{value} can be two days. Write the name of the month."
    return None


@dataclass(frozen=True)
class Known:
    """A value that the texts may state."""

    origin: Literal["sheet", "brief", "dates"]
    #: The label of the fact, or the field of the brief or the campaign.
    label: str
    figure: Figure


@dataclass(frozen=True)
class Finding:
    """Words in a text that no fact backs, or that are an older value of ``fact``."""

    start: int
    end: int
    quote: str
    figure: Figure | None = None
    fact: Fact | None = None


@dataclass(frozen=True)
class OldValue:
    """A place where a text still has an older value of a fact."""

    path: str
    before: str
    quote: str
    after: str
    #: The new value in the notation of the text. ``None``: change it by hand.
    replacement: str | None


class FactSheet:
    """What is known about a campaign: its facts, and the figures in its brief and dates."""

    def __init__(
        self,
        facts: Iterable[Fact] = (),
        brief: BriefDraft | None = None,
        dates: CampaignDates | None = None,
    ) -> None:
        self.facts = tuple(facts)
        self._sheet: list[Known] = []
        self._former: list[tuple[Fact, Figure]] = []
        for fact in self.facts:
            if fact.kind is FactKind.CLAIM:
                figures = find_figures(fact.value)
            else:
                figures = read_value(fact.kind, fact.value)
                self._former += [(fact, f) for v in fact.former for f in read_value(fact.kind, v)]
            self._sheet += [Known("sheet", fact.label, figure) for figure in figures]
        brief = brief or BriefDraft()
        self.given = _given(brief, dates or CampaignDates())
        self._words = (
            *(text for _, text in _texts(brief)),
            *(f"{fact.label} {fact.value}" for fact in self.facts),
        )
        self._claims = [_phrase(f.value) for f in self.facts if f.kind is FactKind.CLAIM]

    def __eq__(self, other: object) -> bool:
        """The same facts, words and figures. Everything else is read from these."""
        return isinstance(other, FactSheet) and (
            (self.facts, self._words, self.given) == (other.facts, other._words, other.given)
        )

    @property
    def known(self) -> list[Known]:
        return [*self._sheet, *self.given]

    def has(self, kind: FactKind) -> bool:
        """Whether a person wrote down a value of this kind."""
        return any(known.figure.kind is kind for known in self._sheet)

    def states(self, known: Known) -> bool:
        """Whether a fact has this value as well."""
        return self._backs(self._sheet, known.figure)

    def replaced(self, known: Known) -> Fact | None:
        """The fact that has a newer value than this figure of the brief."""
        for fact, former in self._former:
            if _same(known.figure, former) and not self.states(known):
                return fact
        return None

    # ------------------------------------------------------------------ #
    # Checking a text
    # ------------------------------------------------------------------ #
    def check(self, text: str, accepted: Collection[str] = ()) -> list[Finding]:
        """What is not backed or out of date in ``text``, in its order.

        A value that a person wrote into the fact sheet wins over the brief: when the price
        went from 29 to 35 EUR, 29 is old even if the brief still has it.
        """
        found = []
        figures = find_figures(text)
        for figure in figures:
            if figure.key in accepted or self._backs(self._sheet, figure):
                continue
            fact = self._older(figure)
            if fact is not None or not self._backs(self.known, figure):
                found.append(Finding(figure.start, figure.end, figure.quote, figure, fact))
        if any(figure.unit and figure.kind is FactKind.NUMBER for _, figure in self._former):
            for figure in find_quantities(text):
                if figure.key in accepted:
                    continue
                inside = any(f.start < figure.end and figure.start < f.end for f in figures)
                fact = self._older(figure)
                if fact and not inside and not self._backs(self._sheet, figure):
                    found.append(Finding(figure.start, figure.end, figure.quote, figure, fact))
        found += self._old_claims(text)
        return sorted(found, key=lambda finding: finding.start)

    def properties(
        self, text: str, accepted: Collection[str] = (), *, english: bool = True
    ) -> list[Property]:
        """The absolute properties in ``text`` that neither the brief nor a fact has."""
        found = not_given(text, self._words, english=english)
        return [item for item in found if item.key not in accepted]

    def from_brief(self, text: str, accepted: Collection[str] = ()) -> list[Figure]:
        """The figures in ``text`` that the brief backs and the fact sheet does not have."""
        brief = [known for known in self.given if known.origin == "brief"]
        return [
            figure
            for figure in find_figures(text)
            if figure.key not in accepted
            and self._backs(brief, figure)
            and not self._backs(self._sheet, figure)
            and self._older(figure) is None
        ]

    @staticmethod
    def _backs(known: Sequence[Known], figure: Figure) -> bool:
        """Whether every part is known: "1 to 14 March" is two known days."""
        same = [k.figure for k in known if _comparable(figure, k.figure)]
        return all(any(agrees(part, p) for k in same for p in k.parts) for part in figure.parts)

    def _older(self, figure: Figure) -> Fact | None:
        for fact, former in self._former:
            if _changes(figure, former, former):
                return fact
        return None

    def _old_claims(self, text: str) -> Iterator[Finding]:
        now = [match.span() for claim in self._claims for match in claim.finditer(text)]
        for fact in self.facts:
            if fact.kind is not FactKind.CLAIM:
                continue
            for match in (m for value in fact.former for m in _phrase(value).finditer(text)):
                if not any(start <= match.start() and match.end() <= end for start, end in now):
                    yield Finding(match.start(), match.end(), match.group(), fact=fact)

    def without_claims(self, text: str) -> str:
        """``text`` with every approved claim blanked out, so that no other check notes it."""
        for claim in self._claims:
            text = claim.sub(lambda match: " " * len(match.group()), text)
        return text

    # ------------------------------------------------------------------ #
    # Notes
    # ------------------------------------------------------------------ #
    def notes(
        self, data: Mapping[str, Any], accepted: Collection[str] = (), *, english: bool = True
    ) -> list[TextNote]:
        """``english``: whether the text is in English (see :func:`.properties.find_properties`)."""
        notes = []
        for path, text in published_fields(data):
            notes += [self.note(path, finding) for finding in self.check(text, accepted)]
            found = self.properties(text, accepted, english=english)
            notes += [property_note(path, item) for item in found]
        return notes

    def note(self, path: str, finding: Finding) -> TextNote:
        if finding.fact is not None:
            message = f"An older value of {finding.fact.label!r}. It is now {finding.fact.value}."
            # "It was 29 EUR" can be meant. The words of an older claim cannot be told apart.
            is_figure = finding.figure is not None
            return TextNote("old_value", path, finding.quote, message, can_accept=is_figure)
        assert finding.figure is not None
        one, many = _NAMES[finding.figure.kind]
        kind = finding.figure.kind
        values = list(dict.fromkeys(k.figure.quote for k in self.known if k.figure.kind is kind))
        there = f" {many.capitalize()} there: {', '.join(values[:3])}." if values else ""
        message = f"This {one} is in neither the brief nor the fact sheet.{there}"
        return TextNote("figure", path, finding.quote, message, can_accept=True)

    # ------------------------------------------------------------------ #
    # Correcting
    # ------------------------------------------------------------------ #
    def old_values(
        self, data: Mapping[str, Any], fact: Fact, accepted: Collection[str] = ()
    ) -> list[OldValue]:
        """Every place that still has an older value of ``fact``."""
        return [
            OldValue(
                path,
                _before(text[: finding.start]),
                finding.quote,
                _after(text[finding.end :]),
                self._replacement(text, finding, fact),
            )
            for path, text in published_fields(data)
            for finding in self.check(text, accepted)
            if finding.fact == fact
        ]

    def corrected(
        self, data: Mapping[str, Any], fact: Fact, accepted: Collection[str] = ()
    ) -> dict[str, Any]:
        """``data`` with the value of ``fact`` in place of its older ones, where that is safe."""
        result = copy.deepcopy(dict(data))
        for path, original in published_fields(data):
            text = original
            for finding in reversed(self.check(original, accepted)):
                new = self._replacement(original, finding, fact) if finding.fact == fact else None
                if new is not None:
                    text = text[: finding.start] + new + text[finding.end :]
            if text != original:
                _put(result, path, text)
        return result

    def _replacement(self, text: str, finding: Finding, fact: Fact) -> str | None:
        if finding.figure is None:
            lower = finding.quote[0].islower() and fact.value[1:2].islower()
            first = fact.value[0].lower() if lower else fact.value[0]
            return first + fact.value[1:]
        (value,) = read_value(fact.kind, fact.value)
        changes: dict[int, Change] = {}
        for known, former in self._former:
            if known == fact:
                changes = {**_changes(finding.figure, former, value), **changes}
        if any(change.new is change.old for change in changes.values()):
            return None  # one price became a range, or the other way round
        return rewritten(text, finding.figure, changes, whole=value)


def property_note(path: str, found: Property) -> TextNote:
    message = (
        "This property is in neither the brief nor the fact sheet. Add it there if you can prove "
        "it, or say it in another way."
    )
    return TextNote("property", path, found.quote, message, can_accept=True)


def _comparable(one: Figure, other: Figure) -> bool:
    if one.kind is not other.kind:
        return False
    return one.unit == other.unit or bool(one.unit & other.unit)


def _same(one: Figure, other: Figure) -> bool:
    return bool(_changes(one, other, other))


def _changes(figure: Figure, former: Figure, value: Figure) -> dict[int, Change]:
    """For each part of ``figure`` that has a value of ``former``: this value and the new one."""
    if not _comparable(figure, former):
        return {}
    pairs = zip(former.parts, value.parts, strict=False)
    news = list(pairs) if len(former.parts) == len(value.parts) else [(p, p) for p in former.parts]
    return {
        i: Change(old, new)
        for i, part in enumerate(figure.parts)
        for old, new in news
        if agrees(part, old)
    }


def described(brief: BriefDraft) -> dict[str, Any]:
    """The fields of the brief whose figures count as facts."""
    return brief.model_dump(include=set(BRIEF_FIELDS))


def _texts(brief: BriefDraft) -> Iterator[tuple[str, str]]:
    """Those fields as single texts, each with its name. The key messages are several."""
    for name, value in described(brief).items():
        for _, text in content_fields({name: value}):
            yield name, text


def _given(brief: BriefDraft, dates: CampaignDates) -> list[Known]:
    """The figures in the brief and the dates of the campaign. Nobody has to type them again."""
    found = [
        Known("brief", name, figure)
        for name, text in _texts(brief)
        for figure in find_figures(text)
    ]
    for label, day in (("start", dates.start), ("end", dates.end)):
        if day is not None:
            found += [Known("dates", label, figure) for figure in find_figures(written(day))]
    seen: dict[tuple[str, str], Known] = {}
    for known in found:
        seen.setdefault((known.origin, known.figure.key), known)
    return list(seen.values())


def _phrase(text: str) -> re.Pattern[str]:
    """Finds a claim word for word, whatever its capitals and line breaks."""
    words = r"\s+".join(map(re.escape, text.split()))
    return re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)


def _before(text: str) -> str:
    """The end of the text in front of a finding, from the start of a word."""
    line = text.rpartition("\n")[2]
    return line if len(line) <= _CONTEXT else "..." + line[-_CONTEXT:].partition(" ")[2]


def _after(text: str) -> str:
    line = text.partition("\n")[0]
    return line if len(line) <= _CONTEXT else line[:_CONTEXT].rpartition(" ")[0] + "..."


def _put(data: Any, path: str, text: str) -> None:
    *parents, last = path.split(".")
    for name in parents:
        data = data[int(name)] if isinstance(data, list) else data[name]
    data[int(last) if isinstance(data, list) else last] = text
