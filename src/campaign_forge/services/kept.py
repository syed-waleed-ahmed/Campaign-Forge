"""How much of a generated text is left in the version that a person approved (ADR-067).

Counted in words, field by field. Punctuation and capital letters are no words, so changing
them is no rewriting. A value that was corrected from the fact sheet is no rewriting either:
the text was right when it was written, and the fact has changed since.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, NamedTuple

from ..agents.fields import is_content
from .compare import field_pairs

_WORD_RE = re.compile(r"\w+(?:['\u2019-]\w+)*")
#: A word between spaces, with nothing around it but the punctuation of a sentence. A part of
#: a link, of a merge field or of a number with a unit is not.
_PLAIN_RE = re.compile(
    r"(?<!\S)[\"'(\u00ab\u201c\u201e\u2018*_#]*"
    r"([^\W\d_]+(?:['\u2019-][^\W\d_]+)*)"
    r"[\"')\u00bb\u201d\u201c\u2019*_.,;:!?\u2026]*(?!\S)"
)
#: The words that a correction took out, and those it put in their place.
Correction = tuple[tuple[str, ...], tuple[str, ...]]


class Word(NamedTuple):
    text: str
    #: A word of a sentence, which can be part of a phrase.
    plain: bool
    #: Only a space is between it and the word before it.
    joined: bool


@dataclass(frozen=True)
class Kept:
    #: The words of the generated text, how many of them are left, and how many are new.
    words: int
    kept: int
    added: int
    #: What a person took out, in pieces that stood together.
    removed: tuple[tuple[Word, ...], ...] = ()

    @property
    def unchanged(self) -> bool:
        return self.kept == self.words and not self.added

    @property
    def alike(self) -> float:
        """How much the two texts have in common (0-1). Added words count here too."""
        longer = max(self.words, self.kept + self.added)
        return self.kept / longer if longer else 1.0


def key_of(word: str) -> str:
    """Words are the same if they differ only in capitals or in the form of the apostrophe."""
    return word.casefold().replace("\u2019", "'")


def keys_of(text: Any) -> list[str]:
    """The words of a field as they are compared. A number that code reads has none."""
    return [key_of(word) for word in _WORD_RE.findall(text)] if isinstance(text, str) else []


def words_of(text: str) -> list[Word]:
    plain = {match.start(1) for match in _PLAIN_RE.finditer(text)}
    words = []
    end = None
    for match in _WORD_RE.finditer(text):
        joined = end is not None and text[end : match.start()].isspace()
        words.append(Word(match[0], match.start() in plain, joined))
        end = match.end()
    return words


def corrections(steps: Iterable[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> list[Correction]:
    """What the corrections of a text replaced, from the versions before and after each one.

    A value that was corrected twice counts from its first to its last form.
    """
    found: list[Correction] = []
    for before, after in steps:
        for path, old, new in field_pairs(before, after):
            if old == new or not is_content(path):
                continue
            gone, come = keys_of(old), keys_of(new)
            for op, a, b, c, d in _opcodes(gone, come):
                if op == "replace":
                    pair = (tuple(gone[a:b]), tuple(come[c:d]))
                    found += [(first, pair[1]) for first, last in found if last == pair[0]]
                    found.append(pair)
    return list(dict.fromkeys(found))


def compare_words(
    generated: Mapping[str, Any],
    approved: Mapping[str, Any],
    corrected: Sequence[Correction] = (),
) -> Kept:
    """What is left of ``generated`` in ``approved``. ``corrected`` words count as kept."""
    total = kept = added = 0
    removed: list[tuple[Word, ...]] = []
    for path, before, after in field_pairs(generated, approved):
        if not is_content(path):
            continue
        old = keys_of(before)
        total += len(old)
        if before == after:
            kept += len(old)
            continue
        new = keys_of(after)
        words: list[Word] = []
        for op, a, b, c, d in _opcodes(old, new):
            if op == "equal":
                kept += b - a
                continue
            left, put_in = _without_corrections(old[a:b], new[c:d], corrected)
            kept += left.count(False)
            added += put_in
            if True in left:
                words = words or words_of(before)
                removed += _pieces(words[a:b], left)
    return Kept(total, kept, added, tuple(removed))


def _without_corrections(
    old: Sequence[str], new: Sequence[str], corrected: Sequence[Correction]
) -> tuple[list[bool], int]:
    """For each old word whether a person took it out and no correction, and how many of the
    new words are not from a correction."""
    by_person = [True] * len(old)
    put_in = len(new)
    for gone, come in corrected:
        start = _find(old, gone)
        if start is not None and _find(new, come) is not None:
            by_person[start : start + len(gone)] = [False] * len(gone)
            put_in -= len(come)
    return by_person, max(put_in, 0)


def _pieces(words: Sequence[Word], wanted: Sequence[bool]) -> list[tuple[Word, ...]]:
    """The wanted words, in pieces that stand together."""
    pieces: list[tuple[Word, ...]] = []
    piece: list[Word] = []
    for word, is_wanted in zip(words, wanted, strict=True):
        if is_wanted:
            piece.append(word)
        elif piece:
            pieces.append(tuple(piece))
            piece = []
    return [*pieces, tuple(piece)] if piece else pieces


def _find(words: Sequence[str], part: Sequence[str]) -> int | None:
    """Where ``part`` starts in ``words``."""
    for start in range(len(words) - len(part) + 1):
        if tuple(words[start : start + len(part)]) == tuple(part):
            return start
    return None


def _opcodes(old: Sequence[str], new: Sequence[str]) -> Sequence[tuple[str, int, int, int, int]]:
    return SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
