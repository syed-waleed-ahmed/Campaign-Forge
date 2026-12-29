"""What code can say about each rule of a brand: its words and its required sentences.

No model is called, so the answer can be given again for every version of a text.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from ..domain.brand import BrandProfile, Disclaimer, PublishedText, term_places
from .fields import content_fields
from .schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    EMAIL_KIND,
    LANDING_KIND,
    PRODUCT_COPY_KIND,
    REPURPOSED_KIND,
    SOCIAL_KIND,
)

#: The texts that people read, by the name that a disclaimer calls them. The core copy is not
#: one: the other texts are made from it.
PUBLISHED: dict[str, PublishedText] = {
    ADS_KIND: "ads",
    SOCIAL_KIND: "social",
    EMAIL_KIND: "email",
    LANDING_KIND: "landing",
    PRODUCT_COPY_KIND: "product",
    ARTICLE_KIND: "article",
    REPURPOSED_KIND: "repurposed",
}
#: Texts that are published one by one, and where their parts are.
_PARTS: dict[str, str] = {
    ADS_KIND: "variants",
    SOCIAL_KIND: "posts",
    EMAIL_KIND: "emails",
    REPURPOSED_KIND: "pieces",
}
#: Fields that are for the team and not for the reader.
_NOT_PUBLISHED = frozenset({"purpose", "visual_idea", "target_keyword"})

RuleKind = Literal["banned_term", "disclaimer", "preferred_term"]
#: ``unused``: a word to use that no text uses, which is no fault. ``not_checked``: the
#: campaign has no text that the rule is about.
RuleStatus = Literal["kept", "broken", "unused", "not_checked"]


@dataclass(frozen=True)
class CheckedText:
    """A text of a campaign: its name, its kind and its data."""

    name: str
    kind: str
    data: Mapping[str, Any]


@dataclass(frozen=True)
class Place:
    """Where a rule is broken. ``quote``: the words, if there are any to point at."""

    text: str
    path: str
    quote: str = ""


@dataclass(frozen=True)
class RuleResult:
    kind: RuleKind
    #: The word or the sentence, as the brand has it.
    rule: str
    status: RuleStatus
    places: tuple[Place, ...] = ()
    #: The texts that need a sentence, in words. Empty for a word.
    where: str = ""


def check_rules(brand: BrandProfile, texts: list[CheckedText]) -> list[RuleResult]:
    """Every rule of the brand that code can decide, in the order of the profile."""
    results = []
    for sentence in brand.disclaimers:
        about = [text for text in texts if _is_about(sentence, text)]
        missing = tuple(
            Place(text.name, path) for text in about for path in _without(sentence.text, text)
        )
        status: RuleStatus = "broken" if missing else "kept" if about else "not_checked"
        results.append(
            RuleResult("disclaimer", sentence.text, status, missing, where=sentence.where)
        )
    for term in brand.banned_terms:
        found = tuple(_places(term, texts))
        status = "broken" if found else "kept" if texts else "not_checked"
        results.append(RuleResult("banned_term", term, status, found))
    for term in brand.preferred_terms:
        used = any(True for _ in _places(term, texts))
        status = "kept" if used else "unused" if texts else "not_checked"
        results.append(RuleResult("preferred_term", term, status))
    return results


def _places(term: str, texts: list[CheckedText]) -> Iterator[Place]:
    for text in texts:
        for path, content in content_fields(text.data):
            for quote in dict.fromkeys(term_places(content, term)):
                yield Place(text.name, path, quote)


def _is_about(sentence: Disclaimer, text: CheckedText) -> bool:
    name = PUBLISHED.get(text.kind)
    return name is not None and (not sentence.required_in or name in sentence.required_in)


def _without(sentence: str, text: CheckedText) -> Iterator[str]:
    """The parts of a text that do not have the sentence. The whole text has no path."""
    wanted = _plain(sentence).rstrip(".!")
    parts: dict[str, Any] = {"": text.data}
    if name := _PARTS.get(text.kind):
        parts = {f"{name}.{number}": part for number, part in enumerate(text.data.get(name) or ())}
    for path, part in parts.items():
        content = "\n".join(
            value
            for field, value in content_fields(part)
            if field.partition(".")[0] not in _NOT_PUBLISHED
        )
        if wanted not in _plain(content):
            yield path


def _plain(text: str) -> str:
    """The words alone: line breaks, capitals and the form of the quotes do not matter."""
    straight = text.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(straight.split()).casefold()
