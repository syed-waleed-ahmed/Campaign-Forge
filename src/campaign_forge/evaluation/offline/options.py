"""How the offline writers follow the optional fields of a brief (ADR-058).

They have texts in English only. For another language they say so in place of the text, so
that nobody takes an English text for a German one, each with a number, because no two emails
may say the same. They leave out what the brief rules out, and the core copy repeats the key
messages.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from itertools import count
from typing import Any

from ...domain.brief import OPTION_LABELS
from ...domain.wording import find_phrase
from ...providers.base import CompletionRequest
from .request import Responder, product_of, prompt_of

#: Values that are the same in every language.
_FIXED = {"platform", "format", "kind", "hashtags"}


def option_of(request: CompletionRequest, name: str) -> str:
    """An optional field with one value, as the framed brief shows it ("" when it is not set)."""
    match = re.search(rf"^- {OPTION_LABELS[name]}: (.+)$", prompt_of(request), re.MULTILINE)
    return match[1].strip() if match else ""


def items_of(request: CompletionRequest, name: str) -> list[str]:
    """An optional field with a list of values."""
    match = re.search(
        rf"^- {OPTION_LABELS[name]}:\n((?:  - .+\n?)+)", prompt_of(request), re.MULTILINE
    )
    return [line[4:].strip() for line in match[1].splitlines()] if match else []


def duration_of(request: CompletionRequest) -> int | None:
    """The weeks the campaign lasts (``None`` when the brief does not say)."""
    text = option_of(request, "duration_weeks")
    return int(text.split()[0]) if text else None


def follow_options(responder: Responder) -> Responder:
    """``responder`` of a writer, with its texts changed to what the brief asks for."""

    def respond(request: CompletionRequest) -> str:
        answer = responder(request)
        language = option_of(request, "language")
        excluded = items_of(request, "exclusions")
        foreign = bool(language) and not language.startswith("English")
        if not foreign and not excluded:
            return answer
        product, numbers = product_of(request), count(1)

        def write(text: str) -> str:
            if foreign and " " in text and not text.startswith("["):
                short = f"({language} text {next(numbers)})"
                stand_in = f"{product} {short}"
                room = max(len(text), 24)  # every field has room for as much
                text = stand_in if len(stand_in) <= room else short[:room]
            for phrase in excluded:
                while found := find_phrase(text, phrase):
                    text = " ".join(text.replace(found, "").split())
            return text or "..."

        try:
            return json.dumps(_rewritten(json.loads(answer), write))
        except json.JSONDecodeError:  # a section of an article is plain text
            words = len(answer.split())
            return write(answer) if not foreign else f"{product} ({language} text) " * words

    return respond


def _rewritten(value: Any, write: Callable[[str], str]) -> Any:
    if isinstance(value, dict):
        return {k: v if k in _FIXED else _rewritten(v, write) for k, v in value.items()}
    if isinstance(value, list):
        return [_rewritten(item, write) for item in value]
    return write(value) if isinstance(value, str) else value
