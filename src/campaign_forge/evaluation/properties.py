"""Absolute words about a product that nobody gave it, such as "100% leak-proof" (ADR-059).

A closed list of English words that say something can be tested or is certain, and of words
for a light weight, which live texts invented for a steel bottle. It does not find a quiet
property such as "fits in your backpack": for that the critic reads the text.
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
#: Not "a heavy bag weighs you down", which is about the reader.
_LIGHT = (
    r"light-?weight|feather-?light|weightless"
    r"|(?:no|hardly any|barely any|minimal|(?:very )?little) (?:extra |added |additional )?weight"
    r"(?! (?:limit|loss|gain))"
    r"|weighs? (?:(?:very |so )?little|(?:almost |next to )?nothing)"
    r"|(?:no (?:extra|added|additional)|hardly any|barely any|minimal|(?:very )?little) bulk"
    r"|minimal burden|reduc(?:es?|ing) (?:extra|added|the) weight"
    r"|without (?:adding )?(?:(?:any|extra|added|heavy|unnecessary) )*(?:weight|bulk)"
    r"|(?:not|never|\w+n['\u2019]t|no longer|without) weigh(?:ing)? (?:you|your [a-z]+) down"
)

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
    rf"|(?P<light>{_LIGHT})"
    r")\b",
    re.IGNORECASE,
)


#: A weight or a word for it. What is light is a matter of opinion once the weight is known.
_WEIGHT = re.compile(
    r"\b(?:light(?:er|est|weight)?|weigh\w*|grams?|\d+(?:[.,]\d+)?\s?(?:g|kg|oz|lbs?))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Property:
    """An absolute property in a text."""

    quote: str
    #: The part that must be given: "leak-proof" of "100% leak-proof". "" for a light weight,
    #: which any weight can back.
    word: str

    @property
    def key(self) -> str:
        return f"property:{_joined(self.word or 'lightweight')}"


def find_properties(text: str, *, english: bool = True) -> list[Property]:
    """Every absolute property in ``text``, in its order.

    "100%" with any word behind it counts only in an ``english`` text: a brief that says "100%
    cotton" gives the "100% cotone" of an Italian text, but no code can see that.
    """
    return [
        Property(match.group(), "" if match["light"] else match["all"] or match.group())
        for match in _ABSOLUTE.finditer(text)
        if english or not match["all"]
    ]


def not_given(text: str, given: Iterable[str], *, english: bool = True) -> list[Property]:
    """The absolute properties in ``text`` whose words are in none of the ``given`` texts,
    each where it comes first."""
    words = " ".join(given)
    known, weighed = _joined(words), _WEIGHT.search(words) is not None
    first: dict[str, Property] = {}
    for found in find_properties(text, english=english):
        if not (_joined(found.word) in known if found.word else weighed):
            first.setdefault(found.key, found)
    return list(first.values())


def _joined(text: str) -> str:
    """Without spaces and hyphens: "leak proof", "leak-proof" and "leakproof" are one word."""
    return re.sub(r"[\s-]+", "", text.casefold())
