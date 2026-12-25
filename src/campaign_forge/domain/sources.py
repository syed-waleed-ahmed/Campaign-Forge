"""User-supplied source documents (the ``input.sources@1`` workflow input).

Sources are the user's own material: notes, competitor lists, exported data, or
pages the user chose to fetch. They become evidence that research agents cite,
and are labeled ``user_provided`` in provenance.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .tables import MAX_NOTATION_EXAMPLES, MAX_NUMBER_CHARS

SOURCES_KIND = "input.sources@1"
MAX_SOURCE_CHARS = 20_000
MAX_SOURCES = 10


class SourceDocument(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    content: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_SOURCE_CHARS)
    ]
    origin: str = Field(default="user", max_length=2000)
    #: Set when the original was over the limit: "first 412 of 1,000 rows".
    cut: str = Field(default="", max_length=200)
    #: Numbers in the rows left out of a table, as (column index, cell). They show whether
    #: 1.234 in the rows that are used means 1234.
    notation: tuple[tuple[int, Annotated[str, Field(max_length=MAX_NUMBER_CHARS)]], ...] = Field(
        default=(), max_length=MAX_NOTATION_EXAMPLES
    )

    @property
    def label(self) -> str:
        """The name, with what was used of it when it is only a part."""
        return f"{self.name} ({self.cut})" if self.cut else self.name


class SourceBundle(BaseModel):
    model_config = ConfigDict(frozen=True)

    documents: tuple[SourceDocument, ...] = Field(default=(), max_length=MAX_SOURCES)
