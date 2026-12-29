"""Words that a person keeps taking out of the texts of a brand (ADR-067).

Code counts, and a person decides. No list of words is built in: what is common in a language
is seen from the approved texts themselves.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cached_property

from .kept import Kept, Word, key_of, keys_of

#: A word is suggested when it was taken out of so many texts, of so many campaigns, and of
#: this share of the approved texts that had it. ADR-067 has the reasons.
MIN_TEXTS = 4
MIN_CAMPAIGNS = 2
MIN_SHARE = 0.8
#: A longer phrase hardly ever comes back word for word.
MAX_WORDS = 4
MAX_CHARS = 60
MAX_SUGGESTIONS = 5
MAX_EXAMPLES = 5

#: The words of a phrase as they are compared, without capitals.
Phrase = tuple[str, ...]


@dataclass(frozen=True)
class Edited:
    """An approved text of a brand, and what a person did to it."""

    campaign_id: str
    item_id: str
    #: The version that an agent wrote, and the one that was approved.
    generated: int
    approved: int
    kept: Kept
    #: Whether nobody but the person changed it.
    by_hand: bool
    before: str
    after: str
    #: The words of the brief. A text that uses them does what it was asked to do.
    asked_for: str

    @property
    def rewritten(self) -> bool:
        """Whether most of it is new. Then it says nothing about a single word."""
        return self.kept.kept * 2 < self.kept.words

    @cached_property
    def written(self) -> str:
        return _line(self.before)

    def taken_out(self) -> dict[Phrase, str]:
        """The phrases that are gone from the whole text, as they were written."""
        if not self.by_hand or not self.kept.removed:
            return {}
        elsewhere = _line(f"{self.after}\n{self.asked_for}")
        return {
            phrase: written
            for piece in self.kept.removed
            for phrase, written in _phrases(piece).items()
            if not _uses(elsewhere, phrase)
        }


@dataclass(frozen=True)
class Suggestion:
    term: str
    #: Taken out of ``texts`` of the ``seen_in`` approved texts that had it.
    texts: int
    seen_in: int
    campaigns: int
    examples: tuple[Edited, ...] = field(repr=False)


def phrase_of(term: str) -> Phrase:
    return tuple(keys_of(term))


def suggestions(
    texts: Iterable[Edited],
    *,
    known: Iterable[str],
    answered: Callable[[Phrase], bool],
) -> list[Suggestion]:
    """The words to suggest as banned, those taken out most often first.

    Args:
        known: The banned and the preferred terms of the brand.
        answered: Whether a person has accepted or rejected this phrase before.
    """
    usable = [text for text in texts if not text.rewritten]
    evidence: dict[Phrase, list[Edited]] = {}
    forms: dict[Phrase, Counter[str]] = {}
    for text in usable:
        for phrase, written in text.taken_out().items():
            evidence.setdefault(phrase, []).append(text)
            forms.setdefault(phrase, Counter())[written] += 1
    frequent = [(phrase, found) for phrase, found in evidence.items() if len(found) >= MIN_TEXTS]
    if not frequent:
        return []
    common = _common_words(usable)
    settled = [phrase_of(term) for term in known]
    shown: list[Suggestion] = []
    seen: list[Phrase] = []
    for phrase, found in sorted(frequent, key=lambda pair: (-len(pair[1]), -len(pair[0]), pair[0])):
        if phrase[0] in common or phrase[-1] in common:
            continue
        campaigns = len({text.campaign_id for text in found})
        seen_in = sum(_uses(text.written, phrase) for text in usable)
        if campaigns < MIN_CAMPAIGNS or len(found) < MIN_SHARE * seen_in:
            continue
        # A part of a phrase says nothing new, also if that phrase was rejected. The rest of
        # it does not either: of "best in class", after "best", neither "in class" nor "class".
        new = not any(_overlap(phrase, other) for other in seen)
        seen.append(phrase)
        if not new:
            continue
        if any(_overlap(phrase, term) for term in settled) or any(map(answered, _parts(phrase))):
            continue
        # Of two forms that are as frequent, the one without capitals.
        term = max(sorted(forms[phrase], reverse=True), key=forms[phrase].__getitem__)
        shown.append(Suggestion(term, len(found), seen_in, campaigns, tuple(found[:MAX_EXAMPLES])))
        if len(shown) == MAX_SUGGESTIONS:
            break
    return shown


def _common_words(texts: Collection[Edited]) -> set[str]:
    """The words that most approved texts have, such as "the" and "our".

    A phrase does not start or end with one: "our groundbreaking" is "groundbreaking".
    """
    counts = Counter(word for text in texts for word in set(keys_of(text.after)))
    return {word for word, count in counts.items() if count * 2 >= len(texts)}


def _phrases(words: Sequence[Word]) -> dict[Phrase, str]:
    """Every phrase of up to :data:`MAX_WORDS` words with only spaces between them, without
    links, merge fields and numbers."""
    found: dict[Phrase, str] = {}
    for start in range(len(words)):
        for end in range(start, min(start + MAX_WORDS, len(words))):
            if not words[end].plain or (end > start and not words[end].joined):
                break
            piece = words[start : end + 1]
            written = " ".join(word.text for word in piece)
            if len(written) <= MAX_CHARS:
                found.setdefault(tuple(key_of(word.text) for word in piece), written)
    return found


def _line(text: str) -> str:
    """A text as :func:`_uses` searches it."""
    return " ".join(key_of(text).split())


def _uses(line: str, phrase: Phrase) -> bool:
    """Whether a text has the phrase, by the same rule as a banned term (``term_counts``)."""
    words = " ".join(phrase)
    return words in line and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", line) is not None


def _parts(phrase: Phrase) -> Iterator[Phrase]:
    for start in range(len(phrase)):
        for end in range(start + 1, len(phrase) + 1):
            yield phrase[start:end]


def _overlap(one: Phrase, other: Phrase) -> bool:
    return one in _parts(other) or other in _parts(one)
