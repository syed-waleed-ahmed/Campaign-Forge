"""What the offline answers read back from a request: the framed brief and the evidence ids."""

from __future__ import annotations

import re
from collections.abc import Callable

from ...providers.base import CompletionRequest

#: The answer of one agent, written from its request alone.
Responder = Callable[[CompletionRequest], str]

_PRODUCT_RE = re.compile(r"Product name:\s*(.+)")
_SHORT = 50
_CHANNELS_RE = re.compile(r"Channels:\s*(.+)")
_EVIDENCE_RE = re.compile(r"\[(ev-[0-9a-f]{12})\]")


def prompt_of(request: CompletionRequest) -> str:
    return "\n".join(message.content for message in request.messages)


def product_of(request: CompletionRequest) -> str:
    """The product as a tagline would name it: a very long name fits in no headline."""
    return _brief_field(request, _PRODUCT_RE, "the product")[:_SHORT].strip()


def channels_of(request: CompletionRequest) -> list[str]:
    raw = _brief_field(request, _CHANNELS_RE, "email")
    return [c.strip() for c in raw.split(",") if c.strip()] or ["email"]


def evidence_ids_of(request: CompletionRequest) -> list[str]:
    """The evidence ids in the prompt, each once, in the order they appear."""
    return list(dict.fromkeys(_EVIDENCE_RE.findall(prompt_of(request))))


def _brief_field(request: CompletionRequest, pattern: re.Pattern[str], default: str) -> str:
    match = pattern.search(prompt_of(request))
    return match.group(1).strip() if match else default
