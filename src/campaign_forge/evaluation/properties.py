"""Absolute words about a product that nobody gave it, such as "100% leak-proof" (ADR-059).

A closed list of English words that say something can be tested or is certain. It does not
find a quiet property such as "fits in your backpack": for that the critic reads the text.
Whether the words are in the brief is all that is compared, so a finding is advice.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_FREE_OF = (
    "bpa|pfas|toxin|chemical|plastic|lead|latex|nickel|paraben|phthalate|sulfate|alcohol|"
    "fragrance|cruelty|sugar|gluten|lactose|dairy|allergen|rust"
)
_SAFE_FOR = "dishwasher|microwave|oven|freezer|food|child|baby|skin|bee|reef"

_ABSOLUTE = re.compile(
    r"\b(?:"
    r"100\s?% (?!of\b)(?P<all>[a-z][\w-]*)"
    # "Proof" alone is evidence, and a "foolproof" recipe is a way of speaking.
    r"|(?!fool|future|bullet|idiot)[a-z]+-?proof(?!-?read)"
    r"|[a-z]+-(?:resistant|repellent)"
    rf"|(?:{_FREE_OF})-free"
    rf"|(?:{_SAFE_FOR})[- ]safe"
    r"|(?:lab|laboratory|field|crash|safety|drop|stress|independently|dermatologically)[- ]tested"
    r"|(?:medical|military|food|aircraft|hospital)[- ]grade"
    r"|certified|patented|patent[- ]pending"
    r"|unbreakable|indestructible|hypoallergenic|antibacterial|non-?toxic"
    r"|(?:zero|no more|never) (?:leaks?|spills?|drips?)"
    r")\b",
    re.IGNORECASE,
)


def absolute_words(text: str) -> list[str]:
    """Every absolute property in ``text``, as it is written there."""
    return [match.group() for match in _ABSOLUTE.finditer(text)]


def not_given(text: str, given: Iterable[str]) -> list[str]:
    """The absolute properties in ``text`` whose words are in none of the ``given`` texts."""
    known = _joined(" ".join(given))
    found = {}
    for match in _ABSOLUTE.finditer(text):
        word = match["all"] or match.group()
        if _joined(word) not in known:
            found.setdefault(match.group().casefold(), match.group())
    return list(found.values())


def _joined(text: str) -> str:
    """Without spaces and hyphens: "leak proof", "leak-proof" and "leakproof" are one word."""
    return re.sub(r"[\s-]+", "", text.casefold())
