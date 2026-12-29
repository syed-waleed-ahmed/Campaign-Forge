"""What changed between two versions of a deliverable, field by field and word by word.

Works on the data of any contract. The items of a list (emails, ads, posts) are matched by
what they have in common, not by their place, because code sorts some lists: moving an email
to another day must not show every email as rewritten.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Literal

#: Values that code computes from the others.
_COMPUTED = frozenset({"warnings", "left_out", "week"})
_WORD_RE = re.compile(r"\S+\s*|\s+")


@dataclass(frozen=True)
class Segment:
    op: Literal["same", "removed", "added"]
    text: str


@dataclass(frozen=True)
class FieldChange:
    """A field that differs. ``path`` is its place in the new version, such as
    ``emails.1.subject``, or in the old one if the field was removed."""

    path: str
    change: Literal["changed", "added", "removed"]
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Difference:
    changes: tuple[FieldChange, ...]
    #: How many fields are the same in both.
    same: int


def compare(old: Mapping[str, Any], new: Mapping[str, Any]) -> Difference:
    changes: list[FieldChange] = []
    same = 0
    for path, before, after in _fields(old, new, ""):
        if before == after:
            same += 1
        elif before is None:
            changes.append(FieldChange(path, "added", (Segment("added", str(after)),)))
        elif after is None:
            changes.append(FieldChange(path, "removed", (Segment("removed", str(before)),)))
        else:
            changes.append(FieldChange(path, "changed", _segments(str(before), str(after))))
    return Difference(tuple(changes), same)


def _fields(old: Any, new: Any, path: str) -> Iterator[tuple[str, Any, Any]]:
    """Every single value with its path, before and after (``None``: not there)."""
    if isinstance(old, Mapping) or isinstance(new, Mapping):
        old, new = old or {}, new or {}
        for name in dict.fromkeys([*new, *old]):
            if name not in _COMPUTED:
                place = f"{path}.{name}" if path else str(name)
                yield from _fields(old.get(name), new.get(name), place)
    elif isinstance(old, list) or isinstance(new, list):
        old, new = old or [], new or []
        for i, j in _pairs(old, new):
            yield from _fields(
                None if i is None else old[i],
                None if j is None else new[j],
                f"{path}.{i if j is None else j}",
            )
    else:
        # An empty text and a missing one look the same to the reader.
        before, after = (None if value == "" else value for value in (old, new))
        if before is not None or after is not None:
            yield path, before, after


def _pairs(old: Sequence[Any], new: Sequence[Any]) -> list[tuple[int | None, int | None]]:
    """Which item of ``old`` became which of ``new``, in the order of ``new``, then what is gone.

    Items with the most text in common go together. The rest are matched in order: a
    rewritten item is a change, not one removed and one added.
    """
    scores = [
        (_common(before, after), -abs(i - j), i, j)
        for i, before in enumerate(old)
        for j, after in enumerate(new)
    ]
    partner: dict[int, int] = {}  # new -> old
    for score, _, i, j in sorted(scores, reverse=True):
        if score and j not in partner and i not in partner.values():
            partner[j] = i
    left = [i for i in range(len(old)) if i not in partner.values()]
    for j in range(len(new)):
        if j not in partner and left:
            partner[j] = left.pop(0)
    return [(partner.get(j), j) for j in range(len(new))] + [(i, None) for i in left]


def _common(old: Any, new: Any) -> int:
    """How many characters of text two items share in the same fields."""
    if isinstance(old, Mapping) and isinstance(new, Mapping):
        return sum(_common(value, new.get(name)) for name, value in old.items())
    if isinstance(old, str) and old == new:
        return len(old)
    return 0


def _segments(old: str, new: str) -> tuple[Segment, ...]:
    before, after = _WORD_RE.findall(old), _WORD_RE.findall(new)
    segments: list[Segment] = []
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    for op, a, b, c, d in matcher.get_opcodes():
        if op == "equal":
            segments.append(Segment("same", "".join(before[a:b])))
            continue
        if b > a:
            segments.append(Segment("removed", "".join(before[a:b])))
        if d > c:
            segments.append(Segment("added", "".join(after[c:d])))
    return tuple(segments)
