"""The conversation about one campaign, and the changes it proposes (ADR-062).

A *turn* is one question of the user with its answer. A *proposal* is a change that the
assistant suggests: it does nothing until the user applies it.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
)

from .brief import OPTION_LABELS, option_text
from .campaign import BriefDraft
from .facts import FactValue
from .refine import Instruction, PartPath, ProposalState

#: The agent's input, and its answer.
QUESTION_INPUT = "question"
QUESTION_KIND = "input.campaign_question@1"
REPLY_KIND = "assistant.reply@1"

MAX_QUESTION = 1500
MAX_ANSWER = 4000
MAX_SUMMARY = 800
#: More than this in one answer is not something a person reads before applying it.
MAX_PROPOSALS = 3

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION)
]


class TurnState(str, Enum):
    WORKING = "working"
    ANSWERED = "answered"
    #: No answer: a limit, an error, or the server stopped. The question can be asked again.
    FAILED = "failed"
    #: The user did not want to wait.
    STOPPED = "stopped"


class ContextBlock(BaseModel):
    """A part of what is known about the campaign. The prompt frames it as data."""

    model_config = ConfigDict(frozen=True)

    label: str
    text: str


class CampaignQuestion(BaseModel):
    """Everything one answer is written from."""

    model_config = ConfigDict(frozen=True)

    question: Question
    context: tuple[ContextBlock, ...] = ()
    #: The conversation is getting long: the answer also sums it up for the next one.
    summarise: bool = False


class AssistantReply(BaseModel):
    """What the model returns. Code checks every proposal later, one by one, because a wrong
    one must not cost the answer."""

    answer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_ANSWER)
    ]
    proposals: list[Any] = Field(default_factory=list)
    summary: str = ""

    @field_validator("proposals", mode="before")
    @classmethod
    def _some(cls, value: object) -> object:
        return [] if value is None else value

    @field_validator("summary", mode="before")
    @classmethod
    def _short(cls, value: object) -> object:
        return "" if value is None else value[:MAX_SUMMARY] if isinstance(value, str) else value


#: A field of the brief as JSON. A budget is an object, and an optional field can be ``None``.
BriefValue = str | int | list[str] | dict[str, str | int] | None


class FieldChange(BaseModel):
    """One field of the brief, as it is and as it would be."""

    model_config = ConfigDict(frozen=True)

    field: str
    old: BriefValue
    new: BriefValue

    @computed_field(description="`old` in words, such as `6 weeks` or `Italian`.")  # type: ignore[prop-decorator]
    @property
    def old_text(self) -> str:
        return self._words(self.old)

    @computed_field(description="`new` in words. Empty: the field would be empty.")  # type: ignore[prop-decorator]
    @property
    def new_text(self) -> str:
        return self._words(self.new)

    def _words(self, value: BriefValue) -> str:
        if self.field not in OPTION_LABELS:
            return ", ".join(value) if isinstance(value, list) else str(value or "")
        read = getattr(BriefDraft.model_validate({self.field: value}), self.field)
        text = option_text(self.field, read)
        return text if isinstance(text, str) else "; ".join(text)


class BriefProposal(BaseModel):
    """Other words in the brief."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["change_brief"] = "change_brief"
    changes: tuple[FieldChange, ...] = Field(min_length=1)


class FactProposal(BaseModel):
    """Another value of one fact. The texts and the brief keep the old one, until the user
    replaces it there."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["change_fact"] = "change_fact"
    fact_id: str
    revision: int = Field(ge=1)
    label: str
    old: FactValue
    new: FactValue
    #: Where the old value comes from. It stays with the fact.
    source: str = ""


class RefineProposal(BaseModel):
    """A request for a change of one text, as in :class:`~.refine.TextChange`."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["refine_text"] = "refine_text"
    item_id: str
    version: int = Field(ge=1)
    part: PartPath = ""
    instruction: Instruction


class GenerateProposal(BaseModel):
    """Writing a text from the brief. It names every text that the run would write."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["generate_text"] = "generate_text"
    name: str
    writes: tuple[str, ...]
    expected_calls: int


Proposal = Annotated[
    BriefProposal | FactProposal | RefineProposal | GenerateProposal, Field(discriminator="kind")
]


class StoredProposal(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    turn_id: str
    change: Proposal
    state: ProposalState = ProposalState.OPEN
    created_at: datetime


class AssistantTurn(BaseModel):
    """One question and what became of it."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    number: int = Field(ge=1)
    run_id: str
    question: str
    #: The name of the member who asked. The conversation belongs to the campaign.
    asked_by: str | None = None
    #: The text that was open when the user asked.
    about: str | None = None
    state: TurnState
    answer: str = ""
    #: Why there is no answer.
    error: str | None = None
    #: Seconds the provider asked to wait.
    retry_after: float | None = None
    #: What was left out of the answer because it was not valid, and why.
    refused: tuple[str, ...] = ()
    #: Numbers in the answer that are not in the campaign's data.
    unknown_numbers: tuple[str, ...] = ()
    #: The conversation up to here in short, for the next question.
    summary: str = ""
    model: str | None = None
    simulated: bool = False
    created_at: datetime
    answered_at: datetime | None = None
