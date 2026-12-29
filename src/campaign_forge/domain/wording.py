"""Finds a phrase word for word in a text, and tells whether two texts say the same."""

from __future__ import annotations

import re
import string
from collections.abc import Iterable

_EDGES = " \t.,;:!?"
_APOSTROPHES = "['\u2019]"
#: What is around a word and does not belong to it. A word is what stands between two spaces:
#: a pattern of letters would cut words of Hindi or Tamil at their vowel signs.
_AROUND = (
    string.punctuation
    + "\u2018\u2019\u201c\u201d\u201e\u00ab\u00bb\u2026\u2013\u2014\u00a1\u00bf\u0964"
)
#: Two texts with this share of common words say the same, in the same or in other words.
#: Measured on 2026-12-29 (docs/BENCHMARKS.md).
SAME_SHARE = 0.7
#: With fewer words than this, common words say nothing: "It costs 29 EUR" and "It weighs 29 g".
_MIN_WORDS = 10
#: Under this many characters even equal texts are no repeat: "Yes, it does."
_MIN_CHARS = 20


def find_phrase(text: str, phrase: str) -> str | None:
    """The first place in ``text`` with the words of ``phrase``, exactly as written there.

    Only whole words count. Upper and lower case, the kind of apostrophe, line breaks and the
    punctuation around the phrase make no difference. Everything else does: a paraphrase is
    not found.
    """
    pattern = _pattern(phrase)
    match = pattern.search(text) if pattern else None
    return match.group(0) if match else None


def _pattern(phrase: str) -> re.Pattern[str] | None:
    words = phrase.strip(_EDGES).split()
    if not words:
        return None
    body = r"\s+".join(re.sub(_APOSTROPHES, _APOSTROPHES, re.escape(word)) for word in words)
    return re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)


def says_the_same(one: str, other: str, may_repeat: Iterable[str] = ()) -> bool:
    """Whether two texts have the same words, or nearly the same ones in any order.

    ``may_repeat``: phrases that both texts have to have. Only what is left is compared, but
    two texts with the same words are the same whatever they consist of. A short text is only
    compared for being equal.
    """
    phrases = tuple(may_repeat)
    return Wording(one, phrases).same_as(Wording(other, phrases))


class Wording:
    """A text made ready to be compared with several others (see :func:`says_the_same`)."""

    def __init__(self, text: str, may_repeat: Iterable[str] = ()) -> None:
        self._words = _words(text)
        self._is_short = len(text) < _MIN_CHARS
        for pattern in filter(None, map(_pattern, may_repeat)):
            text = pattern.sub(" ", text)
        own = _words(text)
        self._own = set(own)
        self._says_little = len(own) < _MIN_WORDS

    def same_as(self, other: Wording) -> bool:
        if self._words == other._words:
            return not (self._is_short or other._is_short)
        if self._says_little or other._says_little:
            return False
        both = len(self._own & other._own)
        return 2 * both >= SAME_SHARE * (len(self._own) + len(other._own))


def _words(text: str) -> list[str]:
    return [word for part in text.casefold().split() if (word := part.strip(_AROUND))]
