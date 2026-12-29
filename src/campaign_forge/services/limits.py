"""What each field of a deliverable accepts, read from its contract.

An editor needs the limits before it sends a text, and a second list of them would go out of
date. So they are read from the JSON Schema of the contract, together with the lengths that
depend on another field, such as the platform of an ad. The contract still decides.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any, Literal

from ..agents.fields import COMPUTED_FIELDS, SEARCH_TITLE_LENGTH
from ..agents.schemas import (
    ADS_KIND,
    ARTICLE_KIND,
    EMAIL_KIND,
    EMAIL_RECOMMENDED,
    MODELS_BY_KIND,
    PLAN_KIND,
    PLATFORM_LIMITS,
    PLATFORM_NAMES,
    REPURPOSE_LIMITS,
    REPURPOSED_KIND,
    SOCIAL_KIND,
    BudgetedPlan,
)
from ..domain import Artifact


@dataclass(frozen=True)
class FieldRule:
    """What one field accepts."""

    type: Literal["text", "number", "list"]
    #: A text that may not be blank.
    required: bool = False
    #: The smallest number, or the fewest items of a list.
    min: int | None = None
    #: The most characters of a text, the largest number, or the most items of a list.
    max: int | None = None
    #: A longer text is allowed, but cut off where people read it.
    recommended: int | None = None
    choices: tuple[str, ...] = ()
    pattern: str | None = None


@dataclass(frozen=True)
class CaseLimit:
    """A length that replaces the one of the field."""

    max: int | None = None
    recommended: int | None = None
    #: ``paragraph``: it holds for each part between blank lines, as in a thread of posts.
    per: Literal["text", "paragraph"] = "text"


@dataclass(frozen=True)
class Case:
    """Lengths that hold while another field of the same item has a certain value."""

    #: The field that decides, such as ``variants[].platform``.
    field: str
    limits: Mapping[str, CaseLimit]
    #: How to name this value to people.
    names: tuple[str, ...] = ()
    #: It is this case if the value is one of ``equals`` or has one of ``contains`` in it. Case
    #: does not matter, and the first case that matches counts.
    equals: tuple[str, ...] = ()
    contains: tuple[str, ...] = ()

    def holds_for(self, item: Mapping[str, Any]) -> bool:
        value = str(item.get(self.field.rpartition(".")[2], "")).strip().casefold()
        return value in self.equals or any(part in value for part in self.contains)


@dataclass(frozen=True)
class TextLimits:
    """The limits of a deliverable. ``[]`` in a path stands for every item of the list."""

    fields: Mapping[str, FieldRule] = field(default_factory=dict)
    cases: tuple[Case, ...] = ()


_RECOMMENDED = {
    EMAIL_KIND: {f"emails[].{name}": length for name, length in EMAIL_RECOMMENDED.items()},
    ARTICLE_KIND: {"title": SEARCH_TITLE_LENGTH},
}


def limits_of(text: Artifact) -> TextLimits:
    """The limits of one text. A plan with a budget has a field more than one without."""
    return text_limits(text.kind, budget=bool(text.data.get("budget")))


@cache
def text_limits(kind: str, *, budget: bool = False) -> TextLimits:
    """The limits of every field that a person can write in a deliverable of this kind."""
    model = BudgetedPlan if budget and kind == PLAN_KIND else MODELS_BY_KIND.get(kind)
    if model is None:
        return TextLimits()
    schema = model.model_json_schema()
    fields = dict(_rules(schema, schema.get("$defs", {}), ""))
    for path, length in _RECOMMENDED.get(kind, {}).items():
        fields[path] = replace(fields[path], recommended=length)
    return TextLimits(fields, tuple(_cases(kind)))


#: A feed folds these, and people open them to read on. A longer one is normal there.
_FOLDED = frozenset({"posts[].caption"})


def shown_lengths(kind: str, data: Mapping[str, Any]) -> dict[str, int]:
    """How much people see of each text in ``data`` that can be cut off, by its place, such as
    ``variants.0.headline``."""
    limits = text_limits(kind)
    shown = {}
    for place, path, item in _texts(data):
        special = next((case.limits for case in limits.cases if case.holds_for(item)), {})
        rule = special.get(path) or limits.fields.get(path)
        if rule is not None and rule.recommended is not None and path not in _FOLDED:
            shown[place] = rule.recommended
    return shown


def _texts(
    item: Mapping[str, Any], place: str = "", path: str = ""
) -> Iterator[tuple[str, str, Mapping[str, Any]]]:
    """Each text with its place, the path of its rule and the item that it belongs to."""
    for name, value in item.items():
        if isinstance(value, str):
            yield f"{place}{name}", f"{path}{name}", item
        elif isinstance(value, list):
            for number, part in enumerate(value):
                if isinstance(part, Mapping):
                    yield from _texts(part, f"{place}{name}.{number}.", f"{path}{name}[].")


def _rules(
    schema: Mapping[str, Any], defs: Mapping[str, Any], path: str
) -> Iterator[tuple[str, FieldRule]]:
    """The rules of ``schema`` and of everything in it, by path."""
    if "$ref" in schema:
        schema = defs[schema["$ref"].rpartition("/")[2]]
    if "anyOf" in schema:  # a value that may be missing
        schema = next(option for option in schema["anyOf"] if option.get("type") != "null")
    kind = schema.get("type")
    if kind == "object":
        for name, part in schema.get("properties", {}).items():
            if name not in COMPUTED_FIELDS:
                yield from _rules(part, defs, f"{path}.{name}" if path else name)
    elif kind == "array":
        yield path, FieldRule("list", min=schema.get("minItems"), max=schema.get("maxItems"))
        yield from _rules(schema["items"], defs, f"{path}[]")
    elif kind == "integer":
        yield path, FieldRule("number", min=schema.get("minimum"), max=schema.get("maximum"))
    elif kind == "string":
        yield (
            path,
            FieldRule(
                "text",
                required=schema.get("minLength", 0) > 0,
                max=schema.get("maxLength"),
                choices=tuple(schema.get("enum", ())),
                pattern=schema.get("pattern"),
            ),
        )


def _cases(kind: str) -> Iterator[Case]:
    if kind in (ADS_KIND, SOCIAL_KIND):
        for key, platform in PLATFORM_NAMES.items():
            lengths = {name: _length(*limit) for name, limit in PLATFORM_LIMITS[key].items()}
            names = platform.names
            if kind == ADS_KIND:
                field = "variants[].platform"
                limits = {f"variants[].{name}": length for name, length in lengths.items()}
            else:  # a feed folds a post where it folds the text of an ad
                field = "posts[].platform"
                text = lengths.get("primary_text")
                limits = {"posts[].caption": text} if text else {}
                if key == "google_search":  # no place for a post
                    names = ()
            yield Case(field, limits, names, platform.equals, platform.contains)
    elif kind == REPURPOSED_KIND:
        for name, length in REPURPOSE_LIMITS.items():
            per: Literal["text", "paragraph"] = "paragraph" if name == "x_thread" else "text"
            limits = {"pieces[].content": CaseLimit(max=length, per=per)}
            yield Case("pieces[].format", limits, equals=(name,))


def _length(length: int, rule: Literal["hard", "recommended"]) -> CaseLimit:
    return CaseLimit(max=length) if rule == "hard" else CaseLimit(recommended=length)
