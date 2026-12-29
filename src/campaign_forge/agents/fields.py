"""Field types and small helpers shared by the output contracts."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, StringConstraints, ValidationInfo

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


def _written_by_code(value: Any, info: ValidationInfo) -> Any:
    """Ignore what a model puts in this field; keep what a stored artifact holds."""
    return [] if LEAVE_OUT in context_of(info) else value


#: One line per item a contract left out, with the reason. Filled by code only.
LeftOut = Annotated[list[str], BeforeValidator(_written_by_code)]


def left_out_markdown(items: list[str]) -> str:
    """The list of left-out items that follows a deliverable (empty when there are none)."""
    if not items:
        return ""
    lines = "\n".join(f"- {cell(item)}" for item in items)
    return f"\n\n**Left out ({len(items)}), still over a limit after the repair:**\n\n{lines}"
