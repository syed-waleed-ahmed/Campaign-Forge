"""The fact sheet of a campaign: what its texts may state as a fact (ADR-048).

A person writes the facts. What a value means (which number, which currency) is read from it
when it is compared with a text, so the sheet keeps the notation of the person.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class FactKind(str, Enum):
    PRICE = "price"
    PERCENTAGE = "percentage"
    RATING = "rating"
    DATE = "date"
    NUMBER = "number"
    #: A sentence that may be used as it is.
    CLAIM = "claim"


FactLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
FactValue = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
FactSource = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class FactDraft(BaseModel):
    """A fact as a person enters it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: FactLabel
    kind: FactKind
    value: FactValue
    #: Where it comes from, in the person's words: a price list, a web address, a colleague.
    source: FactSource = ""


class Fact(BaseModel):
    """A line of the fact sheet. ``revision`` grows with every change."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    label: str
    kind: FactKind
    value: str
    source: str = ""
    #: The values it had before, newest first. A text that has one of them is out of date.
    former: tuple[str, ...] = ()
    revision: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime
    #: The name of the member who made the last change. Empty for the user of the computer and
    #: for an API key.
    changed_by: str | None = None
