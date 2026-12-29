"""Absolute words about a product that nobody gave it, such as "100% leak-proof" (ADR-059).

A closed list of English words that say something can be tested or is certain. It does not
find a quiet property such as "fits in your backpack": for that the critic reads the text.
Whether the words are in the brief is all that is compared, so a finding is advice. Texts in
other languages have some of the words too, such as "BPA-free", but there no finding says
nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_FREE_OF = (
    "bpa|pfas|toxin|chemical|plastic|lead|latex|nickel|paraben|phthalate|sulfate|alcohol|"
    "fragrance|cruelty|sugar|gluten|lactose|dairy|allergen|rust|leak|spill"
)
_SAFE_FOR = "dishwasher|microwave|oven|freezer|food|child|baby|skin|bee|reef"

_ABSOLUTE = re.compile(
    r"\b(?:"
    # Not "100% of the energy", and not "il 100% dell'energia" either.
    r"100\s?% (?!(?:off?|d[aiu]|de(?:[ilmnrs]|ll[aeo]?|gli)?)\b)(?P<all>[a-z][\w-]*)"
    # "Proof" alone is evidence, and a "foolproof" recipe is a way of speaking.
    r"|(?!fool|future|bullet|idiot)[a-z]+-?proof(?!-?read)"
    r"|[a-z]+-(?:resistant|repellent)"
    rf"|(?:{_FREE_OF})-free"
    rf"|(?:{_SAFE_FOR})[- ]safe"
    r"|(?:lab|laboratory|field|crash|safety|drop|stress|independently|dermatologically)[- ]tested"
    r"|(?:medical|military|food|aircraft|hospital)[- ]grade"
    r"|certified|patented|patent[- ]pending"
    r"|unbreakable|indestructible|hypoallergenic|antibacterial|non-?toxic"
    r"|(?:zero|no(?: more)?|never) (?:leaks?|spills?|drips?)"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Property:
    """An absolute property in a text."""

    quote: str
    #: The part that must be given: "leak-proof" of "100% leak-proof".
    word: str

    @property
    def key(self) -> str:
        return f"property:{_joined(self.word)}"


def find_properties(text: str, *, english: bool = True) -> list[Property]:
    """Every absolute property in ``text``, in its order.

    "100%" with any word behind it counts only in an ``english`` text: a brief that says "100%
    cotton" gives the "100% cotone" of an Italian text, but no code can see that.
    """
    return [
        Property(match.group(), match["all"] or match.group())
        for match in _ABSOLUTE.finditer(text)
        if english or not match["all"]
    ]


def not_given(text: str, given: Iterable[str], *, english: bool = True) -> list[Property]:
    """The absolute properties in ``text`` whose words are in none of the ``given`` texts,
    each where it comes first."""
    known = _joined(" ".join(given))
    first: dict[str, Property] = {}
    for found in find_properties(text, english=english):
        if _joined(found.word) not in known:
            first.setdefault(found.key, found)
    return list(first.values())


def _joined(text: str) -> str:
    """Without spaces and hyphens: "leak proof", "leak-proof" and "leakproof" are one word."""
    return re.sub(r"[\s-]+", "", text.casefold())
