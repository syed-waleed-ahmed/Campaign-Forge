"""The parts of a text: one email, one ad, one headline, one field of an item.

A part is named by its place in the data, such as ``emails.1`` or ``emails.1.subject``. A
model that rewrites a part returns only that part. Code puts it in its place, so nothing else
in the text can change (ADR-061).
"""

from __future__ import annotations

import copy
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from .fields import (
    BANNED_TERMS,
    COMPUTED_FIELDS,
    EXCLUSIONS,
    WRITTEN_BY_CODE,
    content_text,
    refused_words,
)
from .repeats import repeats_in
from .schemas import (
    ADS_KIND,
    EMAIL_KIND,
    LANDING_KIND,
    MODELS_BY_KIND,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    VISUALS_KIND,
)

#: What decides which rules an item is held to. A model that rewrites the item cannot change
#: it, or it could take an ad out of its limit by calling it an ad for another platform.
_FIXED: dict[str, frozenset[str]] = {
    ADS_KIND: frozenset({"platform"}),
    SOCIAL_KIND: frozenset({"platform"}),
    REPURPOSED_KIND: frozenset({"format"}),
    LANDING_KIND: frozenset({"kind"}),
}
#: Two emails with one subject look like a mistake, but one offer has one call to action and
#: one line such as "Free returns" under all its ads, and a purpose or a mood only sorts items.
_MAY_REPEAT: dict[str, frozenset[str]] = {
    ADS_KIND: frozenset({"call_to_action", "description"}),
    EMAIL_KIND: frozenset({"call_to_action", "purpose"}),
    VISUALS_KIND: frozenset({"mood"}),
}
#: What an item says, by the first of these fields that it has. Two items with the same one
#: are one item twice, whatever their headlines are.
_MAIN_TEXTS = ("primary_text", "caption", "body", "content", "question", "text", "description")
#: Settings that are no text of their own. They change with the item they belong to.
_SETTINGS = WRITTEN_BY_CODE | COMPUTED_FIELDS | {"aspect_ratio"}

#: What the app calls an item, for the lists whose name does not say it.
_ITEM_NAMES = {
    "variants": "ad",
    "faq": "question",
    "proof": "proof point",
    "bullets": "bullet point",
    "activities": "activity",
}


class BannedTermError(ValueError):
    """A part uses words that the brand never uses or that the brief rules out."""


def parts_of(kind: str, data: Mapping[str, Any]) -> Iterator[str]:
    """Every part of a text that can be rewritten alone, in the order of the text."""
    fixed = _FIXED.get(kind, frozenset()) | _SETTINGS
    for name, value in data.items():
        if name in fixed:
            continue
        if isinstance(value, str):
            yield name
        elif isinstance(value, list):
            for number, item in enumerate(value):
                place = f"{name}.{number}"
                if isinstance(item, str):
                    yield place
                elif isinstance(item, Mapping):
                    yield place
                    for field, text in item.items():
                        if isinstance(text, str) and field not in fixed:
                            yield f"{place}.{field}"


def part_name(part: str) -> str:
    """A part as the app calls it: ``variants.1.headline`` is "ad 2, headline"."""
    names: list[str] = []
    for step in part.split("."):
        if step.isdecimal() and names:
            one = _ITEM_NAMES.get(names[-1], names[-1].removesuffix("s"))
            names[-1] = f"{one} {int(step) + 1}"
        else:
            names.append(step.replace("_", " "))
    return ", ".join(names)


def part_called(name: str, parts: Iterable[str]) -> str | None:
    """The part with this name, however its capitals and commas are written, or this place."""
    wanted = _bare(name)
    return next((part for part in parts if part == name or _bare(part_name(part)) == wanted), None)


def _bare(name: str) -> list[str]:
    return re.findall(r"\w+", name.casefold())


def part_at(data: Any, part: str) -> Any:
    """The value at ``part``, or the whole data for an empty one.

    Raises:
        KeyError: if there is no such part.
    """
    value = data
    for step in part.split(".") if part else ():
        if isinstance(value, Mapping) and step in value:
            value = value[step]
        elif isinstance(value, list) and step.isdigit() and int(step) < len(value):
            value = value[int(step)]
        else:
            raise KeyError(part)
    return value


def without_computed(value: Any) -> Any:
    """``value`` without what code works out: what a writer writes, and what a model is shown."""
    if isinstance(value, Mapping):
        return {k: without_computed(v) for k, v in value.items() if k not in COMPUTED_FIELDS}
    if isinstance(value, list):
        return [without_computed(item) for item in value]
    return value


def main_text(value: Any) -> Any:
    """The text that a part stands for: its own, or of an item the field that says the most."""
    if not isinstance(value, Mapping):
        return value
    return next((value[name] for name in _MAIN_TEXTS if name in value), value)


@dataclass(frozen=True)
class PartEdit:
    """The one place in a text that a new value may go to."""

    kind: str
    data: Mapping[str, Any]
    part: str
    banned: tuple[str, ...] = ()
    #: What the brief rules out.
    excluded: tuple[str, ...] = ()
    #: Sentences that belong into every item (see :func:`.repeats.repeats_in`).
    may_repeat: tuple[str, ...] = ()

    @property
    def old(self) -> Any:
        """The part as it is, without what code works out."""
        return without_computed(part_at(self.data, self.part))

    def elsewhere(self) -> list[Any]:
        """What a new version of this part must not repeat. For a line: every other line of the
        items, because the preview text of one email is no new subject for another. For a whole
        item: the main texts of the others. None where a text may repeat."""
        name, _, place = self.part.partition(".")
        number, _, field = place.partition(".")
        if not number or field in _MAY_REPEAT.get(self.kind, ()):
            return []
        if isinstance(self.old, Mapping):
            texts = [main_text(item) for n, item in enumerate(self.data[name]) if n != int(number)]
        else:
            places = [p for p in parts_of(self.kind, self.data) if "." in p and p != self.part]
            texts = [part_at(self.data, p) for p in places]
        return [text for text in texts if text and isinstance(text, str)]

    def repeated(self, new: Any) -> str | None:
        """What the item of this part would say again with ``new``, such as "email 1".

        ``None`` also if it said the same as another one before: that is no fault of ``new``.
        """
        return None if self._same_as(self.data) else self._same_as(self._with(self.merged(new)))

    def _same_as(self, data: Mapping[str, Any]) -> str | None:
        item = ".".join(self.part.split(".")[:2])
        for repeat in repeats_in(data, self.may_repeat):
            if f"{repeat.path}.".startswith(f"{item}."):
                return repeat.earlier
            if f"{repeat.earlier_path}.".startswith(f"{item}."):
                return repeat.item
        return None

    def shape(self) -> Any:
        """What a model has to return for this part: its fields, with the text left out."""
        old = self.old
        if not isinstance(old, Mapping):
            return "..."
        fixed = _FIXED.get(self.kind, frozenset())
        return {
            name: "..." if isinstance(value, str) else ["..."] if isinstance(value, list) else value
            for name, value in old.items()
            if name not in fixed
        }

    def merged(self, new: Any) -> Any:
        """``new`` as the value of the part. A field that it leaves out keeps its old text.

        Raises:
            ValueError: if it is not a value for this part.
        """
        old = self.old
        if not isinstance(old, Mapping):
            if not isinstance(new, str) or not new.strip():
                raise ValueError("'item' must be the new text of the part")
            return new.strip()
        fixed = _FIXED.get(self.kind, frozenset())
        given = (
            {name: value for name, value in new.items() if name in old and name not in fixed}
            if isinstance(new, Mapping)
            else {}
        )
        if not given:
            raise ValueError(f"'item' must be an object with the fields {', '.join(self.shape())}")
        return {**old, **given}

    def put(self, new: Any) -> BaseModel:
        """The whole text with ``new`` in the place of the part, held to the text's contract.

        Raises:
            BannedTermError: if ``new`` uses a term that the brand never uses, or words that
                the brief rules out.
            ValueError: if the text would break its contract.
        """
        value = self.merged(new)
        # Only the part is checked: a person may have used the term somewhere else.
        ruled_out = {BANNED_TERMS: self.banned, EXCLUSIONS: self.excluded}
        if problem := refused_words(content_text({"part": value}), ruled_out):
            reason = "" if self.excluded else "the brand never does, so "
            raise BannedTermError(f"the text {problem}; {reason}rewrite it")
        try:
            return MODELS_BY_KIND[self.kind].model_validate(self._with(value))
        except ValidationError as exc:
            raise ValueError(
                "; ".join(
                    f"{'.'.join(map(str, e['loc'])) or 'the text'}: "
                    f"{e['msg'].removeprefix('Value error, ')}"
                    for e in exc.errors(include_url=False)
                )
            ) from None

    def _with(self, value: Any) -> dict[str, Any]:
        data = copy.deepcopy(dict(self.data))
        *above, last = self.part.split(".")
        holder = part_at(data, ".".join(above))
        if isinstance(holder, list):
            holder[int(last)] = value
        else:
            holder[last] = value
        return data
