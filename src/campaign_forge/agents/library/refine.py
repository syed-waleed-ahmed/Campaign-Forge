"""How a writer is asked to change a text that it wrote before (ADR-061).

The writer keeps its role, its task and its contract. What changes is the end of the prompt:
the text as it is now, framed as data, and the instruction of the person. The instruction is
the only part of it that is not framed: it is what the person asks for.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationInfo, model_validator

from ...domain.artifacts import Artifact
from ...domain.language import language_name
from ...domain.refine import CHANGE_INPUT, TextChange
from ...domain.review import PREVIOUS_DRAFT_INPUT
from ...security.untrusted import frame_untrusted, neutralise_markers
from ..fields import EXCLUSIONS, OWN_POINT, context_of, may_leave_out
from ..parts import PartEdit, without_computed

#: Added to the prompt version of the writer. Raise it with every change of the words below.
PROMPT_VERSION = "refine.1"
#: Validation-context key with the :class:`PartEdit` that an answer is for.
PART_EDIT = "part_edit"
#: In the request's metadata, so that the offline demo knows what is asked. Never sent.
TASK = "refine"
#: Characters of the whole text that are shown next to the part to change.
MAX_CONTEXT_CHARS = 6000
#: The labels of the framed text.
WHOLE_LABEL, PART_LABEL = "the text so far", "the part to write again"

#: The text is not a source: what an earlier answer made up would stay in it for good.
FACTS_RULE = (
    "In every new sentence, facts, numbers, prices, properties and promises come only from the "
    "brief, the user's sources if there are any above, and what the user says here. That the "
    "text says something now is no proof: leave out a claim that none of them supports."
)


class PartAnswer(BaseModel):
    """What a model returns for one part of a text."""

    item: Any

    @model_validator(mode="after")
    def _fits(self, info: ValidationInfo) -> PartAnswer:
        edit = context_of(info).get(PART_EDIT)
        if isinstance(edit, PartEdit):
            edit.put(self.item)  # raises what is wrong with it, for the repair
            if not may_leave_out(info) and (other := edit.repeated(self.item)):
                raise ValueError(f"the new part says the same as {other}; {OWN_POINT}")
        return self


@dataclass(frozen=True)
class ChangeRequest:
    """What takes the place of the usual end of the prompt."""

    ending: str
    #: Set if only one part of the text is written again.
    edit: PartEdit | None


def change_request(
    inputs: Mapping[str, Artifact], kind: str, banned: Iterable[str], may_repeat: Iterable[str] = ()
) -> ChangeRequest | None:
    """The change that this run is for, or ``None`` if nobody asked for one."""
    if CHANGE_INPUT not in inputs or PREVIOUS_DRAFT_INPUT not in inputs:
        return None
    change = inputs[CHANGE_INPUT].as_model(TextChange)
    draft = inputs[PREVIOUS_DRAFT_INPUT]
    rules = f"{FACTS_RULE}{same_language(inputs)}"
    if not change.part:
        return ChangeRequest(f"{_whole_text(draft.data, change.instruction)}{rules}", None)
    edit = PartEdit(
        kind, draft.data, change.part, tuple(banned), excluded(inputs), tuple(may_repeat)
    )
    return ChangeRequest(f"{_one_part(edit, change.instruction)}{rules}", edit)


def excluded(inputs: Mapping[str, Artifact]) -> tuple[str, ...]:
    """What the brief rules out. A whole text is held to it by its contract, a part is not."""
    return tuple(_of_brief(inputs, EXCLUSIONS) or ())


def same_language(inputs: Mapping[str, Artifact]) -> str:
    """The language of the brief once more, for a request that is in another one."""
    language = _of_brief(inputs, "language")
    if not language:
        return ""
    return f" Write in {language_name(language)}, also if the user writes in another language."


def _of_brief(inputs: Mapping[str, Artifact], field: str) -> Any:
    return inputs["brief"].data.get(field) if "brief" in inputs else None


def as_json(value: Any) -> str:
    return json.dumps(without_computed(value), ensure_ascii=False, indent=1)


def shown_text(data: Mapping[str, Any]) -> str:
    """The text as a framed block, cut if it is long."""
    text = as_json(data)
    if len(text) > MAX_CONTEXT_CHARS:
        text = f"{text[:MAX_CONTEXT_CHARS]}\n[cut here: the text goes on]"
    return frame_untrusted(text, label=WHOLE_LABEL)


def _whole_text(data: Mapping[str, Any], instruction: str) -> str:
    """The end of the prompt that asks for the whole text again."""
    return (
        "\n\nThat task is done. This is the text now, as JSON:\n"
        f"{frame_untrusted(as_json(data), label=WHOLE_LABEL)}\n\n"
        f"The user asks for this change:\n{neutralise_markers(instruction)}\n\n"
        "Make this change and no other. Copy everything that it does not touch word for word. "
    )


def _one_part(edit: PartEdit, instruction: str) -> str:
    """The end of the prompt that asks for one part of the text again."""
    return (
        "\n\nThat task is done. This is the text now, as JSON:\n"
        f"{shown_text(edit.data)}\n\n"
        "Only this part of it is written again:\n"
        f"{frame_untrusted(as_json(edit.old), label=PART_LABEL)}\n\n"
        f"The user asks for this change to it:\n{neutralise_markers(instruction)}\n\n"
        "Make this change to this part and no other. Copy what it does not touch word for word, "
        "and keep the length limits of the task. "
    )


def part_shape(edit: PartEdit) -> str:
    return json.dumps({"item": edit.shape()}, ensure_ascii=False)
