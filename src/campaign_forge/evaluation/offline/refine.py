"""Offline answers for a change of a text and for options (ADR-061).

They show that something changed and that it is simulated. They do not follow the instruction:
that takes a model.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

from ...agents.fields import content_fields
from ...agents.library.refine import PART_LABEL, TASK, WHOLE_LABEL
from ...agents.parts import part_at
from ...providers.base import CompletionRequest
from .request import Responder, prompt_of

#: The shortest limit of any text, so that a marked text still fits.
_SHORTEST_LIMIT = 30
_COUNT_RE = re.compile(r"Write (\d) options for this part")


def is_change(request: CompletionRequest) -> bool:
    """Whether a writer is asked to change its text, and not to write one."""
    return request.metadata.get("task") == TASK


def changed(request: CompletionRequest) -> str:
    """The text of the request with its longest field marked as changed."""
    prompt = prompt_of(request)
    part = _framed(prompt, PART_LABEL)
    if part is not None:
        return json.dumps({"item": _marked(part, "Simulated")})
    return json.dumps(_marked(_framed(prompt, WHOLE_LABEL), "Simulated"))


def _options(request: CompletionRequest) -> str:
    prompt = prompt_of(request)
    asked = _COUNT_RE.search(prompt)
    part = _framed(prompt, PART_LABEL)
    options = [
        _marked("Another text" if part is None else deepcopy(part), f"Simulated {number}")
        for number in range(1, 1 + (int(asked.group(1)) if asked else 2))
    ]
    return json.dumps({"options": options})


def _framed(prompt: str, label: str) -> Any:
    """The JSON in the last framed block with this label."""
    blocks = re.findall(
        rf"<<<BEGIN UNTRUSTED DATA: {label} \[\w+\]>>>\n(.*?)\n<<<END UNTRUSTED DATA",
        prompt,
        re.DOTALL,
    )
    return json.loads(blocks[-1]) if blocks else None


def _marked(value: Any, mark: str) -> Any:
    """``value`` with ``mark`` in front of its longest text, which stays within its limit."""
    if isinstance(value, str):
        inner = value.startswith("[") and value.endswith("]")  # a placeholder stays one
        text = f"{mark}: {value[1:-1] if inner else value}"
        room = max(len(value) - 2 * inner, _SHORTEST_LIMIT)
        if len(text) > room:
            text = text[: room + 1].rpartition(" ")[0] or text[:room]
        return f"[{text}]" if inner else text
    path, _ = max(content_fields(value), key=lambda field: len(field[1]))
    *above, last = path.split(".")
    holder = part_at(value, ".".join(above))
    if isinstance(holder, list):
        holder[int(last)] = _marked(holder[int(last)], mark)
    else:
        holder[last] = _marked(holder[last], mark)
    return value


RESPONDERS: dict[str, Responder] = {"option_writer": _options}
