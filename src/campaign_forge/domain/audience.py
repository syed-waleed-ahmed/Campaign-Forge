"""Audiences that several campaigns can start from (ADR-055).

A campaign that uses one takes its text over into the brief. What the audience says later
does not change a campaign by itself.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..models import MAX_AUDIENCE_LEN

MAX_CRITERIA, MAX_PERSONAS = 10, 4

#: ``demo``: the offline demo wrote it in place of a model.
Author = Literal["person", "model", "demo"]
AudienceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Criterion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PersonaText(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)
    ]


class Persona(PersonaText):
    """A typical person of the audience, and who wrote the lines about them.

    Only personas have an author: nothing else of an audience is ever suggested.
    """

    by: Author = "person"


class AudienceText(BaseModel):
    """What a person writes about an audience."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: AudienceName
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_AUDIENCE_LEN)
    ]
    #: What tells who belongs to it: an age, a place, a job.
    criteria: tuple[Criterion, ...] = Field(default=(), max_length=MAX_CRITERIA)
    personas: tuple[PersonaText, ...] = Field(default=(), max_length=MAX_PERSONAS)

    @model_validator(mode="after")
    def _fits_a_brief(self) -> AudienceText:
        over = len(self.brief_text()) - MAX_AUDIENCE_LEN
        if over > 0:
            raise ValueError(
                f"The audience is {over} characters longer than a brief can hold "
                f"({MAX_AUDIENCE_LEN}, all parts together)."
            )
        return self

    def brief_text(self) -> str:
        """The audience as the brief of a campaign has it."""
        lines = [self.description]
        if self.criteria:
            lines.append(f"Criteria: {'; '.join(self.criteria)}.")
        lines.extend(f"{persona.name}: {persona.description}" for persona in self.personas)
        return "\n".join(lines)


class AudienceProfile(AudienceText):
    """An audience as it is kept, with the authors of its personas."""

    personas: tuple[Persona, ...] = Field(default=(), max_length=MAX_PERSONAS)

    @classmethod
    def signed(cls, text: AudienceText, suggested: Iterable[Persona]) -> AudienceProfile:
        """``text`` with its authors: whoever changes a suggested persona has written it."""
        authors: dict[tuple[str, str], Author] = {(p.name, p.description): p.by for p in suggested}
        return cls(
            name=text.name,
            description=text.description,
            criteria=text.criteria,
            personas=tuple(
                Persona(
                    name=p.name,
                    description=p.description,
                    by=authors.get((p.name, p.description), "person"),
                )
                for p in text.personas
            ),
        )


class Audience(BaseModel):
    """A stored audience. ``revision`` grows with every change."""

    model_config = ConfigDict(frozen=True)

    id: str
    profile: AudienceProfile
    revision: int = Field(ge=1)
    updated_at: datetime
