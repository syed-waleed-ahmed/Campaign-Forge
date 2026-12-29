"""What a person asks for in one text of a campaign: a change, or options to choose from (ADR-061).

A *part* is a place in the data of a text, such as ``emails.1`` or ``emails.1.subject``. An
empty part is the whole text.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .artifacts import ARTIFACT_KIND_PATTERN, Artifact
from .campaign import VersionOrigin

#: The input that turns a writer's run into a change of its own text.
CHANGE_INPUT = "change"
CHANGE_KIND = "input.text_change@1"
OPTION_REQUEST_INPUT = "request"
OPTION_REQUEST_KIND = "input.option_request@1"
#: Options to choose from: what the option writer returns, and what waits for a person.
OPTIONS_KIND = "content.options@1"

#: As long as the note of a version, where the instruction ends up.
MAX_INSTRUCTION = 500
MAX_OPTIONS = 5

PartPath = Annotated[
    str, StringConstraints(pattern=r"^([a-z_]+(\.(\d{1,3}|[a-z_]+))*)?$", max_length=100)
]
Instruction = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_INSTRUCTION)
]


class TextChange(BaseModel):
    """A change that a person asked for. The run keeps it, so its record says what it is for."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    #: The version that the person was looking at.
    version: int = Field(ge=1)
    part: PartPath = ""
    instruction: Instruction


class OptionRequest(BaseModel):
    """A request for several versions of one part, with the text that the part is in."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    version: int = Field(ge=1)
    part: PartPath = Field(min_length=1)
    #: What the options should be like. May be empty.
    instruction: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=MAX_INSTRUCTION)
    ] = ""
    count: int = Field(default=3, ge=2, le=MAX_OPTIONS)
    kind: str = Field(pattern=ARTIFACT_KIND_PATTERN)
    data: dict[str, Any]


def asked_change(inputs: Mapping[str, Artifact]) -> TextChange | OptionRequest | None:
    """What a person asked for, read from the inputs of a run (``None``: it is another run)."""
    for artifact in inputs.values():
        if artifact.kind == CHANGE_KIND:
            return artifact.as_model(TextChange)
        if artifact.kind == OPTION_REQUEST_KIND:
            return artifact.as_model(OptionRequest)
    return None


class Dropped(BaseModel):
    """How many of the options that a model wrote were left out by code, by reason."""

    model_config = ConfigDict(frozen=True)

    #: The same as another option, as the part now, or as what the text has in another place.
    same: int = 0
    #: Over a limit, or against another rule of the text.
    limit: int = 0
    #: With a term that the brand never uses, or with words that the brief rules out.
    banned: int = 0


class TextOptions(BaseModel):
    """The options that a person can pick from. Each one fits the part as it is."""

    model_config = ConfigDict(frozen=True)

    options: list[Any] = Field(min_length=1, max_length=MAX_OPTIONS)
    #: How many the user asked for. A change that came late is one text.
    asked: int = 1
    dropped: Dropped = Dropped()


class ProposalState(str, Enum):
    """What became of something that waits for a person."""

    OPEN = "open"
    APPLIED = "applied"
    DISMISSED = "dismissed"


class OptionSet(BaseModel):
    """Options for one part of a text, waiting for a person or decided by one."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    item_id: str
    run_id: str
    #: The origin of the version that picking an option makes. ``refined``: the text was
    #: edited while the change was written, so a person decides whether it is still wanted.
    origin: VersionOrigin
    version: int = Field(ge=1)
    part: PartPath
    instruction: str
    #: A :class:`TextOptions` with who wrote it.
    artifact: Artifact
    state: ProposalState = ProposalState.OPEN
    #: The version that picking one made.
    applied_version: int | None = None
    created_at: datetime

    @property
    def options(self) -> TextOptions:
        return self.artifact.as_model(TextOptions)

    @property
    def simulated(self) -> bool:
        """Whether the offline demo wrote them and not a model."""
        return self.artifact.produced_by.provider == "fake"
