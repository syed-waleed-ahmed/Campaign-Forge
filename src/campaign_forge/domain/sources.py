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
#: Characters of the address of a document that one request has.
MAX_ORIGIN_CHARS = 200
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

    @property
    def source(self) -> str:
        """Where it is from: its address, or that the user gave it."""
        return self.origin if self.origin.startswith("http") else f"user:{self.name}"


class SourceBundle(BaseModel):
    model_config = ConfigDict(frozen=True)

    documents: tuple[SourceDocument, ...] = Field(default=(), max_length=MAX_SOURCES)


class Room(BaseModel):
    """How much of the user's documents one request of a step has. The step declares it.

    A provider measures a request in tokens, and they are estimated from its bytes: a character
    of English has one, one of Japanese three. So ``limit`` counts bytes of UTF-8, and it counts
    all that is sent of a document: the line that names it, and its text.
    """

    model_config = ConfigDict(frozen=True)

    limit: int = Field(ge=0)
    #: Whether the line that names a document says where it is from.
    origin: bool = False


class Reading(BaseModel):
    """What one request has of a document."""

    model_config = ConfigDict(frozen=True)

    #: The line that names it: the title with the day, and where it is from if the step says so.
    name: str
    #: How many characters of its address that line has. 0: none.
    address: int
    #: The text from its start, as far as it is read.
    text: str


def readings(documents: Sequence[SourceDocument], room: Room) -> list[Reading]:
    """What one request has of each document when all of them together have ``room``.

    The line that names a document is sent whole, but for an address of more than
    ``MAX_ORIGIN_CHARS`` characters. The texts share what these lines leave, by :func:`shares`.
    What a step sends and what a person is told beforehand both come from here, for the
    documents in the same order: of texts of one size, one gets what is left over.
    """
    names = [_named(document, room) for document in documents]
    left = max(room.limit - sum(_size(name) for name, _ in names), 0)
    sizes = shares([_size(document.content) for document in documents], left)
    return [
        Reading(name=name, address=address, text=_start(document.content, size))
        for document, (name, address), size in zip(documents, names, sizes, strict=True)
    ]


def _named(document: SourceDocument, room: Room) -> tuple[str, int]:
    """The line that names a document, and how many characters of its address it has."""
    if not room.origin:
        return document.heading, 0
    source = document.source
    kept = source[:MAX_ORIGIN_CHARS]
    mark = "..." if kept != source else ""
    return f"{document.heading} - {kept}{mark}", len(kept) if source == document.origin else 0


def _size(text: str) -> int:
    return len(text.encode("utf-8"))


def _start(text: str, size: int) -> str:
    """The start of ``text`` that has at most ``size`` bytes, in whole characters."""
    if _size(text) <= size:
        return text
    return text.encode("utf-8")[:size].decode("utf-8", errors="ignore")


def shares(sizes: Sequence[int], limit: int) -> list[int]:
    """How much of each text is read when all of them together may have ``limit``.

    The short ones stay whole and the long ones share what is left, so that a long first text
    never crowds out the last one.
    """
    shared = [0] * len(sizes)
    left = limit
    for done, place in enumerate(sorted(range(len(sizes)), key=sizes.__getitem__)):
        shared[place] = min(sizes[place], left // (len(sizes) - done))
        left -= shared[place]
    return shared
