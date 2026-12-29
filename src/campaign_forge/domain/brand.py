"""Brand profiles (``brand.profile@1``): the voice and vocabulary a brand's content follows.

A profile is created by the ``brand_strategist`` agent or written by hand, stored
per tenant scope in memory, and passed to a workflow as its ``brand`` input.

Banned and preferred terms are checked by code (:func:`term_counts`), not by a
model, so a brand check is reproducible: the same text always gives the same hits.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

BRAND_KIND = "brand.profile@1"
MAX_TERMS = 25

Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]

#: The kinds of texts that a disclaimer can be required in.
PublishedText = Literal["ads", "social", "email", "landing", "product", "article", "repurposed"]
MAX_DISCLAIMERS = 5
_NEEDED_IN: dict[PublishedText, str] = {
    "ads": "every ad",
    "social": "every social post",
    "email": "every email",
    "landing": "the landing page",
    "product": "the product description",
    "article": "the article",
    "repurposed": "every repurposed piece",
}

MAX_SLUG_CHARS = 60

_SLUG_RE = re.compile(r"[^a-z0-9]+")
#: Differences in these characters do not make another brand.
_SEPARATORS_RE = re.compile(r"[\s\-_.,:;!?'\"()\u2018\u2019\u201c\u201d]+")


def brand_slug(name: str) -> str:
    """The key of a brand name: lower-case words joined by hyphens.

    Two names share a key only if they differ in case, spacing or sentence
    punctuation. When the key cannot show a letter or sign of the name (an umlaut, or
    the signs in C++ and C#), or the name is long, it ends with a short hash of the name.
    """
    plain = unicodedata.normalize("NFKC", name).casefold()
    identity = _SEPARATORS_RE.sub("-", plain).strip("-") or plain
    slug = _SLUG_RE.sub("-", plain).strip("-")
    if slug == identity and len(slug) <= MAX_SLUG_CHARS:
        return slug
    return hashed_slug(slug or "brand", identity)


def hashed_slug(slug: str, identity: str) -> str:
    """``slug``, shortened if needed, with a short hash of ``identity`` at the end."""
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:8]
    return f"{slug[: MAX_SLUG_CHARS - 9].strip('-')}-{digest}"


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            unique.append(value)
    return unique


def _term_pattern(term: str) -> re.Pattern[str]:
    """Whole-word, case-insensitive; any run of whitespace matches a space in the term."""
    body = r"\s+".join(re.escape(part) for part in term.split())
    return re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)


def term_counts(text: str, terms: Iterable[str]) -> dict[str, int]:
    """How often each term occurs in ``text`` as a whole word or phrase."""
    return {term: len(_term_pattern(term).findall(text)) for term in terms if term.strip()}


def term_places(text: str, term: str) -> list[str]:
    """The words of ``text`` that match ``term``, exactly as they are written there."""
    return [match.group() for match in _term_pattern(term).finditer(text)]


class Disclaimer(BaseModel):
    """A sentence that must be in the brand's texts, word for word (checked by code)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: Line
    #: The kinds of texts that need it. Empty: every one that is published.
    required_in: list[PublishedText] = Field(default_factory=list, max_length=7)

    @field_validator("required_in")
    @classmethod
    def _each_once(cls, value: list[PublishedText]) -> list[PublishedText]:
        return list(dict.fromkeys(value))

    @property
    def where(self) -> str:
        """The texts that need it, in words."""
        *most, last = [_NEEDED_IN[name] for name in self.required_in] or ["every published text"]
        return f"{', '.join(most)} and {last}" if most else last


class BrandProfile(BaseModel):
    """A practical brand voice guide: what writers follow, and what code checks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    voice: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    tone_words: list[Term] = Field(default_factory=list, max_length=8)
    audience: str = Field(default="", max_length=400)
    values: list[Line] = Field(default_factory=list, max_length=8)
    #: Things the brand's content always does.
    guidelines: list[Line] = Field(default_factory=list, max_length=10)
    #: Things the brand's content never does.
    avoid: list[Line] = Field(default_factory=list, max_length=10)
    preferred_terms: list[Term] = Field(default_factory=list, max_length=MAX_TERMS)
    #: Words or phrases that must not appear in the brand's content (checked by code).
    banned_terms: list[Term] = Field(default_factory=list, max_length=MAX_TERMS)
    visual_style: str = Field(default="", max_length=600)
    disclaimers: list[Disclaimer] = Field(default_factory=list, max_length=MAX_DISCLAIMERS)

    @field_validator(
        "tone_words", "values", "guidelines", "avoid", "preferred_terms", "banned_terms"
    )
    @classmethod
    def _unique(cls, value: list[str]) -> list[str]:
        return _dedupe(value)

    @model_validator(mode="after")
    def _no_conflicting_terms(self) -> BrandProfile:
        banned = {t.casefold() for t in self.banned_terms}
        clash = sorted(t for t in self.preferred_terms if t.casefold() in banned)
        if clash:
            raise ValueError(f"terms are both preferred and banned: {', '.join(clash)}")
        return self

    @property
    def slug(self) -> str:
        return brand_slug(self.name)

    def without_text_rules(self) -> BrandProfile:
        """The profile without what code checks in every text."""
        return self.model_copy(
            update={"banned_terms": [], "preferred_terms": [], "disclaimers": []}
        )

    def fingerprint(self) -> str:
        """Identifies the content of the profile: the same content gives the same result.

        Fields that are not used are left out, so a field that a later version adds does not
        make every stored brand look changed.
        """
        content = self.model_dump_json(exclude_defaults=True)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]

    def digest(self) -> str:
        lines = [f"Brand: {self.name}", f"Voice: {self.voice}"]
        if self.tone_words:
            lines.append(f"Tone words: {', '.join(self.tone_words)}")
        if self.audience:
            lines.append(f"Audience: {self.audience}")
        if self.values:
            lines.append(f"Values: {'; '.join(self.values)}")
        if self.guidelines:
            lines.append(f"Always: {'; '.join(self.guidelines)}")
        if self.avoid:
            lines.append(f"Never: {'; '.join(self.avoid)}")
        if self.preferred_terms:
            lines.append(f"Preferred terms: {', '.join(self.preferred_terms)}")
        if self.banned_terms:
            lines.append(f"Banned terms: {', '.join(self.banned_terms)}")
        for sentence in self.disclaimers:
            lines.append(f"Required word for word in {sentence.where}: {sentence.text}")
        if self.visual_style:
            lines.append(f"Visual style: {self.visual_style}")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        def bullets(items: list[str]) -> str:
            return "\n".join(f"- {item}" for item in items) or "- (none)"

        return (
            f"**Brand:** {self.name}\n\n**Voice:** {self.voice}\n\n"
            f"**Tone words:** {', '.join(self.tone_words) or '(none)'}\n\n"
            + (f"**Audience:** {self.audience}\n\n" if self.audience else "")
            + f"**Values:**\n{bullets(self.values)}\n\n"
            f"**Always:**\n{bullets(self.guidelines)}\n\n"
            f"**Never:**\n{bullets(self.avoid)}\n\n"
            f"**Preferred terms:** {', '.join(self.preferred_terms) or '(none)'}\n\n"
            f"**Banned terms:** {', '.join(self.banned_terms) or '(none)'}"
            + (f"\n\n**Visual style:** {self.visual_style}" if self.visual_style else "")
            + "".join(
                f"\n\n**Required ({', '.join(d.required_in) or 'every published text'}):** {d.text}"
                for d in self.disclaimers
            )
        )
