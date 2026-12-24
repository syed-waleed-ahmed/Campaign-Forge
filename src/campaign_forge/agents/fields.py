"""Field types and small helpers shared by every output contract (waves 1 and 2)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BeforeValidator, StringConstraints, ValidationInfo

from ..parsing import LEAVE_OUT

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


def clip(text: str, limit: int = 160) -> str:
    """Collapse whitespace and shorten to ``limit`` characters with an ellipsis."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def cell(text: str) -> str:
    """Escape a value for a Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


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
