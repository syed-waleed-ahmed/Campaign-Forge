"""Field types and small helpers shared by the output contracts."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Annotated, Any, TypeVar

from pydantic import (
    BaseModel,
    BeforeValidator,
    StringConstraints,
    ValidationInfo,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from ..domain.brand import term_counts
from ..domain.wording import find_phrase
from ..parsing import LEAVE_OUT
from .repeats import repeats_in

ItemT = TypeVar("ItemT", bound=BaseModel)

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

# Texts with a limit of their own, because a page, a shop or a search engine cuts them off.
ButtonText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
#: A search result shows about this much of a title.
SEARCH_TITLE_LENGTH = 60
SearchTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SEARCH_TITLE_LENGTH)
]
PageTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=70)]
Keyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ProductTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
MetaDescription = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
]
Bullet = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


_T = TypeVar("_T")
#: ``ByCode[int]``: a number that code fills. The schema that a model is asked for leaves such a
#: field out (ADR-060).
ByCode = SkipJsonSchema[_T]


def clip(text: str, limit: int = 160) -> str:
    """Collapse whitespace and shorten to ``limit`` characters with an ellipsis."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def cell(text: str) -> str:
    """Escape a value for a Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


def prose(text: str) -> str:
    """Text of several lines for Markdown, which would otherwise join its single line breaks."""
    return re.sub(r"(?<=\S)[ \t]*\n(?=[ \t]*\S)", "  \n", text.strip())


def bullets(items: Iterable[str]) -> str:
    """The items as a Markdown list ("- (none)" when there are none)."""
    return "\n".join(f"- {cell(item)}" for item in items) or "- (none)"


def word_count(text: str) -> int:
    return len(re.findall(r"[\w'-]+", text))


class ChecklistItem(BaseModel):
    """One check of a page, computed by code."""

    name: str
    passed: bool
    detail: str


def checklist_score(items: Sequence[ChecklistItem]) -> float:
    """The share of checks that passed (0-1)."""
    return round(sum(item.passed for item in items) / len(items), 3)


def failed_checks(items: Sequence[ChecklistItem]) -> str:
    """The names of the failed checks, for a digest."""
    return ", ".join(item.name for item in items if not item.passed) or "none"


def checklist_text(items: Sequence[ChecklistItem]) -> str:
    """The checks as a list for a prompt."""
    return "\n".join(
        f"- {item.name}: {'ok' if item.passed else 'FAILED'} ({item.detail})" for item in items
    )


def checklist_markdown(items: Sequence[ChecklistItem]) -> str:
    """The checks as a Markdown task list."""
    return "\n".join(
        f"- [{'x' if item.passed else ' '}] {item.name}: {item.detail}" for item in items
    )


def context_of(info: ValidationInfo) -> dict[str, Any]:
    """The validation context as a dict (empty when none was given)."""
    return info.context if isinstance(info.context, dict) else {}


def from_model(info: ValidationInfo) -> bool:
    """Whether a model has just written this, and not a person or an artifact that is stored."""
    return LEAVE_OUT in context_of(info)


def may_leave_out(info: ValidationInfo) -> bool:
    """Whether a contract may drop items over a hard limit (no repair is left)."""
    return bool(context_of(info).get(LEAVE_OUT))


class FieldProblems(ValueError):
    """Rules that a contract checks for several fields at once, each problem with its field.

    The message is for the model that repairs its answer. ``places`` are for the person who
    edits the text: (the field below the one that was checked, what is wrong with it).
    """

    def __init__(self, message: str, places: Iterable[tuple[str, str]]) -> None:
        super().__init__(message)
        self.places = tuple(places)


#: Values that code computes from the others. Nobody edits them, and a comparison skips them.
COMPUTED_FIELDS = frozenset(
    {"warnings", "left_out", "week", "share_percent", "word_count", "budget", "budget_amount"}
)


#: Data fields that hold values written by code (labels, numbers), not content.
WRITTEN_BY_CODE = frozenset(
    {"platform", "format", "warnings", "left_out", "weeks", "day", "send_day"}
)


def content_fields(data: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Every content string in an artifact's data with its place, such as ``emails.1.body``.

    Skips the fields written by code.
    """
    if isinstance(data, str):
        yield path, data
    elif isinstance(data, Mapping):
        for key, item in data.items():
            if key not in WRITTEN_BY_CODE:
                yield from content_fields(item, f"{path}.{key}" if path else str(key))
    elif isinstance(data, (list, tuple)):
        for number, item in enumerate(data):
            yield from content_fields(item, f"{path}.{number}" if path else str(number))


def is_content(path: str) -> bool:
    """Whether the field at this place holds words that somebody wrote."""
    return WRITTEN_BY_CODE.isdisjoint(path.split("."))


#: Fields of a text that only the team reads: what an email is for, the idea for a picture,
#: the name of a sequence, what a piece was made from. They are in English, as the plan is, and
#: a key message there tells readers nothing. The forms of the web app mark the same ones.
FOR_THE_TEAM = ("name", "purpose", "source", "visual_idea")


def fields_for_readers(data: Any) -> Iterator[tuple[str, str]]:
    """Those of :func:`content_fields` of a text that its readers see."""
    for path, text in content_fields(data):
        if path.rpartition(".")[2] not in FOR_THE_TEAM:
            yield path, text


def content_text(data: Any) -> str:
    """Every content string in an artifact's data, skipping fields written by code."""
    return "\n".join(text for _, text in content_fields(data))


#: Validation-context key with the terms a brand never uses. Set when a brand is in play.
BANNED_TERMS = "banned_terms"


def banned_problem(text: str, banned: Iterable[str]) -> str:
    """The banned terms ``text`` uses, as a problem to repair ("" when it uses none)."""
    used = sorted(term for term, count in term_counts(text, banned).items() if count)
    if not used:
        return ""
    return f"uses the banned term{'s' if len(used) > 1 else ''} {', '.join(map(repr, used))}"


#: Validation-context key with what the brief rules out (its field of the same name).
EXCLUSIONS = "exclusions"


def refused_words(text: str, context: Mapping[str, Any]) -> str:
    """The words of ``text`` that the brand or the brief rules out, as a problem to repair."""
    excluded = [quote for e in context.get(EXCLUSIONS) or () if (quote := find_phrase(text, e))]
    problems = (
        banned_problem(text, context.get(BANNED_TERMS) or ()),
        f"uses {', '.join(map(repr, excluded))}, which the brief rules out" if excluded else "",
    )
    return " and ".join(filter(None, problems))


def banned_in(item: BaseModel, info: ValidationInfo) -> str:
    """:func:`refused_words` for one item of a deliverable, with the brand and brief of the run."""
    return refused_words(content_text(item.model_dump(mode="json")), context_of(info))


def banned_places(item: BaseModel, info: ValidationInfo, path: str = "") -> list[tuple[str, str]]:
    """The fields of ``item`` with words that are ruled out, for :class:`FieldProblems`."""
    context = context_of(info)
    return [
        (place, problem)
        for place, text in content_fields(item.model_dump(mode="json"), path)
        if (problem := refused_words(text, context))
    ]


def item_places(
    name: str,
    items: Sequence[ItemT],
    info: ValidationInfo,
    broken: Callable[[ItemT], Mapping[str, str]],
) -> list[tuple[str, str]]:
    """Where the items of the list ``name`` break a rule: what ``broken`` says of the fields of
    one item, and the words in it that are ruled out."""
    places = []
    for index, item in enumerate(items):
        place = f"{name}.{index}"
        places += [(f"{place}.{field}", problem) for field, problem in broken(item).items()]
        places += banned_places(item, info, place)
    return places


#: Validation-context key with the sentences that belong into every item. A writer that sets it
#: is asked once to write items again that say the same.
MAY_REPEAT = "may_repeat"
OWN_POINT = (
    "give each one a point of its own, and leave out the facts that this point does not need"
)


def repeat_problems(text: BaseModel, info: ValidationInfo) -> list[str]:
    """What to repair about the items of ``text`` that say the same as an earlier one.

    Only while a repair is possible: such a text can be published, so after that it is kept,
    and a note tells the person.
    """
    may_repeat = context_of(info).get(MAY_REPEAT)
    if may_repeat is None or not from_model(info) or may_leave_out(info):
        return []
    found = repeats_in(text.model_dump(mode="json"), may_repeat)
    if not found:
        return []
    return [*(repeat.message for repeat in found), OWN_POINT]


class OnBrand(BaseModel):
    """A deliverable that is refused as a whole while it uses words that are ruled out, or
    while a model can still give its items different points."""

    @model_validator(mode="after")
    def _keeps_the_rules(self, info: ValidationInfo) -> OnBrand:
        problems = repeat_problems(self, info)
        if problem := banned_in(self, info):
            reason = "" if context_of(info).get(EXCLUSIONS) else "the brand never does, so "
            problems.insert(0, f"the text {problem}; {reason}rewrite it without")
        if problems:
            raise FieldProblems("; ".join(problems), banned_places(self, info))
        return self


def _written_by_code(value: Any, info: ValidationInfo) -> Any:
    """Ignore what a model puts in this field; keep what a stored artifact holds."""
    return [] if from_model(info) else value


def unless_from_model(value: Any, info: ValidationInfo) -> Any:
    """The same for a single value: ``None`` in the answer of a model."""
    return None if from_model(info) else value


#: One line per item a contract left out, with the reason. Filled by code only.
LeftOut = Annotated[ByCode[list[str]], BeforeValidator(_written_by_code)]


def left_out_markdown(items: list[str]) -> str:
    """The list of left-out items that follows a deliverable (empty when there are none)."""
    if not items:
        return ""
    lines = "\n".join(f"- {cell(item)}" for item in items)
    return f"\n\n**Left out ({len(items)}), still against a rule after the repair:**\n\n{lines}"
