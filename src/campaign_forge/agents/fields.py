"""Field types and small helpers shared by the output contracts."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    BeforeValidator,
    StringConstraints,
    ValidationInfo,
    model_validator,
)

from ..domain.brand import term_counts
from ..domain.wording import find_phrase
from ..parsing import LEAVE_OUT

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

# Texts with a limit of their own, because a page, a shop or a search engine cuts them off.
ButtonText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
SearchTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
PageTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=70)]
Keyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ProductTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
MetaDescription = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
]
Bullet = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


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


def may_leave_out(info: ValidationInfo) -> bool:
    """Whether a contract may drop items over a hard limit (no repair is left)."""
    return bool(context_of(info).get(LEAVE_OUT))


#: Data fields that hold values written by code (labels, numbers), not content.
_WRITTEN_BY_CODE = frozenset(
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
            if key not in _WRITTEN_BY_CODE:
                yield from content_fields(item, f"{path}.{key}" if path else str(key))
    elif isinstance(data, (list, tuple)):
        for number, item in enumerate(data):
            yield from content_fields(item, f"{path}.{number}" if path else str(number))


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


class OnBrand(BaseModel):
    """A deliverable that is refused as a whole while it uses words that are ruled out."""

    @model_validator(mode="after")
    def _no_banned_terms(self, info: ValidationInfo) -> OnBrand:
        if problem := banned_in(self, info):
            reason = "" if context_of(info).get(EXCLUSIONS) else "the brand never does, so "
            raise ValueError(f"the text {problem}; {reason}rewrite it without")
        return self


def _written_by_code(value: Any, info: ValidationInfo) -> Any:
    """Ignore what a model puts in this field; keep what a stored artifact holds."""
    return [] if LEAVE_OUT in context_of(info) else value


def unless_from_model(value: Any, info: ValidationInfo) -> Any:
    """The same for a single value: ``None`` in the answer of a model."""
    return None if LEAVE_OUT in context_of(info) else value


#: One line per item a contract left out, with the reason. Filled by code only.
LeftOut = Annotated[list[str], BeforeValidator(_written_by_code)]


def left_out_markdown(items: list[str]) -> str:
    """The list of left-out items that follows a deliverable (empty when there are none)."""
    if not items:
        return ""
    lines = "\n".join(f"- {cell(item)}" for item in items)
    return f"\n\n**Left out ({len(items)}), still over a limit after the repair:**\n\n{lines}"
