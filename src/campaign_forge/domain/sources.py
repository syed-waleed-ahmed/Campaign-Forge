"""User-supplied source documents (the ``input.sources@1`` workflow input).

Sources are the user's own material: notes, competitor lists, exported data, or
pages the user chose to fetch. They become evidence that research agents cite,
and are labeled ``user_provided`` in provenance.
"""

from __future__ import annotations

import string
from collections.abc import Sequence
from datetime import date
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from .tables import MAX_NOTATION_EXAMPLES, MAX_NUMBER_CHARS

SOURCES_KIND = "input.sources@1"
#: The name of the input in every workflow and agent that takes sources.
SOURCES_INPUT = "sources"
MAX_SOURCE_CHARS = 20_000
MAX_SOURCES = 10
_BLANKS = string.whitespace.replace("\t", "")


def trim(text: str) -> str:
    """``text`` without the spaces and line breaks around it; ``""`` if there is nothing else.

    Outer tabs stay: in a tab-separated table each one is an empty cell, and without it
    every other cell of its row moves to the wrong column.
    """
    return text.strip(_BLANKS) if text.strip() else ""


class SourceDocument(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    content: Annotated[
        str,
        BeforeValidator(lambda value: trim(value) if isinstance(value, str) else value),
        StringConstraints(min_length=1, max_length=MAX_SOURCE_CHARS),
    ]
    origin: str = Field(default="user", max_length=2000)
    #: The day the text is from, if the user said so.
    dated: date | None = None
    #: Set when the original was over the limit: "first 412 of 1,000 rows".
    cut: str = Field(default="", max_length=200)
    #: Numbers in the rows left out of a table, as (column index, cell). They show whether
    #: 1.234 in the rows that are used means 1234.
    notation: tuple[tuple[int, Annotated[str, Field(max_length=MAX_NUMBER_CHARS)]], ...] = Field(
        default=(), max_length=MAX_NOTATION_EXAMPLES
    )

    @property
    def heading(self) -> str:
        """The name, with the day of the text where it is known."""
        return f"{self.name} ({self.dated.isoformat()})" if self.dated else self.name

    @property
    def label(self) -> str:
        """The name, with what was used of it when it is only a part."""
        return f"{self.name} ({self.cut})" if self.cut else self.name


class SourceBundle(BaseModel):
    model_config = ConfigDict(frozen=True)

    documents: tuple[SourceDocument, ...] = Field(default=(), max_length=MAX_SOURCES)


def shares(sizes: Sequence[int], limit: int) -> list[int]:
    """How much of each text is read when all of them together may have ``limit`` characters.

    The short ones stay whole and the long ones share what is left, so that a long first text
    never crowds out the last one.
    """
    shared = [0] * len(sizes)
    left = limit
    for done, place in enumerate(sorted(range(len(sizes)), key=sizes.__getitem__)):
        shared[place] = min(sizes[place], left // (len(sizes) - done))
        left -= shared[place]
    return shared
