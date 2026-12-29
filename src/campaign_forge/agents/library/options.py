"""The option writer: several versions of one part of a text, to choose from (ADR-061).

One call returns all of them, because a model that sees its other options makes them more
different than one that is asked again. It works in the role and with the task of the agent
that writes this kind of text, so it knows the same brief, brand and limits.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, ClassVar

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from ...core.agent import AgentCategory, AgentOutput, InputSpec, visible
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.refine import (
    CHANGE_INPUT,
    MAX_OPTIONS,
    OPTION_REQUEST_INPUT,
    OPTION_REQUEST_KIND,
    OPTIONS_KIND,
    Dropped,
    OptionRequest,
    TextOptions,
)
from ...domain.review import PREVIOUS_DRAFT_INPUT, REVIEW_FEEDBACK_INPUT
from ...domain.wording import says_the_same
from ...providers.base import CompletionRequest
from ...security.untrusted import frame_untrusted, neutralise_markers, with_untrusted_policy
from ..brief_rules import SCHEDULED
from ..fields import context_of
from ..parts import BannedTermError, PartEdit, main_text
from ..schemas import EMAIL_KIND
from .common import (
    BRIEF,
    JSON_ONLY,
    StructuredAgent,
    agent_output,
    banned_terms,
    make_spec,
    may_repeat,
    with_options,
)
from .content import (
    AdCopyAgent,
    CopywriterAgent,
    EmailMarketingAgent,
    SocialMediaAgent,
    from_the_reader,
    own_point,
)
from .creative import ArtDirectionAgent
from .refine import (
    FACTS_RULE,
    PART_EDIT,
    PART_LABEL,
    as_json,
    excluded,
    same_language,
    shown_text,
)
from .web_content import LandingPageAgent, ProductDescriptionAgent, RepurposerAgent

#: The agents whose texts can be changed in parts, by what they write.
WRITERS: dict[str, type[StructuredAgent]] = {
    agent.spec.output_kind: agent
    for agent in (
        CopywriterAgent,
        AdCopyAgent,
        SocialMediaAgent,
        EmailMarketingAgent,
        LandingPageAgent,
        ProductDescriptionAgent,
        RepurposerAgent,
        ArtDirectionAgent,
    )
}
_NOT_CONTEXT = {REVIEW_FEEDBACK_INPUT, PREVIOUS_DRAFT_INPUT, CHANGE_INPUT, BRIEF.name}
#: Written on top of what the user asked for, so that one that code drops costs the user nothing.
SPARE_OPTIONS = 2
#: Only for a part of up to so many characters. Seven of them take half the room of one answer;
#: with a long part, such as a whole email, the spare ones could cut the answer off.
MAX_SPARE_CHARS = 500
#: Validation-context key: the person said what the options should be like.
_WISH = "wish"
#: An email, or the body of one.
_EMAIL_BODY = re.compile(r"emails\.\d+(?:\.body)?")


def _context_inputs() -> tuple[InputSpec, ...]:
    """What any of the writers can read. All optional: each kind of text has some of it."""
    found = {
        item.name: InputSpec(name=item.name, kind=item.kind, required=False)
        for agent in WRITERS.values()
        for item in agent.spec.inputs
        if item.name not in _NOT_CONTEXT
    }
    return tuple(found.values())


def usable_options(
    edit: PartEdit, answers: list[Any], *, wish: bool = False
) -> tuple[list[Any], Dropped, list[str]]:
    """The answers that a person can pick, how many were dropped, and what was wrong.

    A model that is asked for another subject likes to return a line of another email, and one
    that is asked for another body likes to say the same in other words. An item is compared as
    a whole with the other options, so that a person can ask for an email that only has a new
    subject, but by its main text with the other items of the text. If it said the same as one
    of them before, that is not the fault of the option. ``wish``: the person said what the
    options should be like, such as "more formal", so they may say what the text says now.
    """
    seen = [_plain(edit.old)]
    elsewhere = [_plain(text) for text in edit.elsewhere()]
    elsewhere = [text for text in elsewhere if text != _plain(main_text(edit.old))]
    kept: list[Any] = []
    problems: list[str] = []
    same = limit = banned = 0
    for number, answer in enumerate(answers, 1):
        try:
            edit.put(answer)
            value = edit.merged(answer)
        except BannedTermError as exc:
            banned += 1
            problems.append(f"option {number}: {exc}")
        except ValueError as exc:
            limit += 1
            problems.append(f"option {number}: {exc}")
        else:
            if _plain(value) in seen or _in_other_words(
                value, kept if wish else [edit.old, *kept], edit
            ):
                same += 1
                problems.append(f"option {number} says the same as another one or as the text now")
            elif _plain(main_text(value)) in elsewhere or edit.repeated(answer):
                same += 1
                problems.append(f"option {number} is already in another place of the text")
            else:
                seen.append(_plain(value))
                kept.append(value)
    return kept, Dropped(same=same, limit=limit, banned=banned), problems


def _in_other_words(value: Any, others: list[Any], edit: PartEdit) -> bool:
    return isinstance(value, str) and any(
        says_the_same(value, other, edit.may_repeat) for other in others
    )


def _plain(value: Any) -> Any:
    """``value`` without what does not make a text different: capitals, spaces and a full stop
    at the end."""
    if isinstance(value, str):
        return " ".join(value.split()).casefold().rstrip(" .")
    if isinstance(value, Mapping):
        return {name: _plain(item) for name, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


class OptionsAnswer(BaseModel):
    """What a model returns. Code sorts out later which options can be used."""

    options: list[Any] = Field(min_length=1, max_length=2 * MAX_OPTIONS)

    @model_validator(mode="after")
    def _some_fit(self, info: ValidationInfo) -> OptionsAnswer:
        context = context_of(info)
        edit = context.get(PART_EDIT)
        if isinstance(edit, PartEdit):
            kept, _, problems = usable_options(edit, self.options, wish=context.get(_WISH, False))
            if not kept:  # one good option is enough: another call would cost more than it helps
                raise ValueError("no option can be used: " + "; ".join(problems))
        return self


class OptionWriterAgent:
    spec = make_spec(
        "option_writer",
        "Option writer",
        "Two to five versions of one part of a text, such as a headline or an email, to choose "
        "from. Code drops the ones that repeat a text, are over a limit or off brand.",
        category=AgentCategory.CONTENT,
        inputs=(
            InputSpec(name=OPTION_REQUEST_INPUT, kind=OPTION_REQUEST_KIND),
            with_options(BRIEF, *SCHEDULED),
            *_context_inputs(),
        ),
        output_kind=OPTIONS_KIND,
        capabilities=("copywriting", "variations"),
        rubric=("on_brief", "variety", "tone_match"),
        max_tokens=2000,
        prompt_version="2",
    )
    output_model: ClassVar[type[TextOptions]] = TextOptions

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        request = inputs[OPTION_REQUEST_INPUT].as_model(OptionRequest)
        writer = WRITERS[request.kind]()
        # This agent declares what any writer reads. This text needs only what its own reads.
        inputs = visible(writer.spec, inputs)
        edit = PartEdit(
            request.kind,
            request.data,
            request.part,
            tuple(banned_terms(inputs)),
            excluded(inputs),
            may_repeat(inputs),
        )
        wish = bool(request.instruction)
        result = ctx.complete_structured(
            self.spec,
            CompletionRequest.from_prompts(
                with_untrusted_policy(f"{writer.role} {JSON_ONLY}"),
                f"{writer.request(inputs)}{_ending(edit, request, same_language(inputs))}",
            ),
            OptionsAnswer,
            validation_context={PART_EDIT: edit, _WISH: wish},
        )
        kept, dropped, _ = usable_options(edit, result.value.options, wish=wish)
        options = TextOptions(options=kept[: request.count], asked=request.count, dropped=dropped)
        notes = [f"{len(options.options)} option(s)"]
        if result.repairs:
            notes.append(f"output repaired {result.repairs} time(s) to meet the contract")
        language = inputs["brief"].data.get("language")
        return agent_output(self.spec, options, result.responses, notes=notes, language=language)


def _reader(request: OptionRequest) -> str:
    """What the writer of the emails was told about a body, for options of one."""
    is_body = request.kind == EMAIL_KIND and _EMAIL_BODY.fullmatch(request.part)
    return f"{from_the_reader('option')} " if is_body else ""


def _ending(edit: PartEdit, request: OptionRequest, language_rule: str) -> str:
    wish = (
        f"The user says what they should be like:\n{neutralise_markers(request.instruction)}\n\n"
        if request.instruction
        else ""
    )
    # Said only where code checks it: a call to action may be the same in all emails.
    no_repeat = (
        "A line that the text already has in another place is no option: write new ones. "
        if edit.elsewhere()
        else ""
    )
    shape = as_json({"options": [edit.shape()] * 2})
    old = as_json(edit.old)
    count = request.count + (SPARE_OPTIONS if len(old) <= MAX_SPARE_CHARS else 0)
    return (
        "\n\nThat task is done. This is the text now, as JSON:\n"
        f"{shown_text(edit.data)}\n\n"
        "The user wants to choose another version of this part of it:\n"
        f"{frame_untrusted(old, label=PART_LABEL)}\n\n{wish}"
        f"Write {count} options for this part. Make them clearly different from each "
        "other and from the part now: another idea or angle, not other words for the same. "
        f"{own_point('option')} {_reader(request)}"
        f"{no_repeat}Each one fits the rest of the text and the length limits of the task. "
        f"{FACTS_RULE}{language_rule}\n\n"
        f"Return ONLY a JSON object of this shape, with {count} options:\n{shape}"
    )
