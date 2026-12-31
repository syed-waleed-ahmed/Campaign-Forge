"""The sources of a campaign: texts that a person gives to its research (ADR-071).

A source is material and no fact. The research steps read it as data that they may cite; what
the texts may state as true is still in the brief and the fact sheet.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from .sources import MAX_SOURCE_CHARS, SourceBundle, SourceDocument, trim

MAX_TITLE_CHARS = 200
MAX_SOURCE_URL_CHARS = 2000


def _one_line(value: object) -> object:
    return " ".join(value.split()) if isinstance(value, str) else value


def _text(value: object) -> object:
    return trim(value.replace("\r\n", "\n")) if isinstance(value, str) else value


SourceTitle = Annotated[
    str, BeforeValidator(_one_line), StringConstraints(min_length=1, max_length=MAX_TITLE_CHARS)
]
SourceText = Annotated[
    str, BeforeValidator(_text), StringConstraints(min_length=1, max_length=MAX_SOURCE_CHARS)
]


class SourceDraft(BaseModel):
    """A source as a person enters it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: SourceTitle
    text: SourceText
    #: The page it is from. Nothing opens it.
    url: str = Field(default="", max_length=MAX_SOURCE_URL_CHARS)
    #: The day the text is from.
    dated: date | None = None


class CampaignSource(BaseModel):
    """A saved source. ``revision`` grows with every change."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    title: str
    text: str
    url: str = ""
    dated: date | None = None
    revision: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime
    #: The name of the member who made the last change. Empty for the user of the computer and
    #: for an API key. No run reads it.
    changed_by: str | None = None


def in_order(sources: Iterable[CampaignSource]) -> list[CampaignSource]:
    """The sources in the order in which a run reads them.

    It follows from what they say, so a source that is removed and added again gives the same
    input, and no step runs for it. What a step reads of sources of one length depends on
    their order, so whatever says beforehand how much is read counts in this order too.
    """
    return sorted(sources, key=_said)


def bundle_of(sources: Iterable[CampaignSource]) -> SourceBundle:
    """The sources as a run reads them, in the order of :func:`in_order`."""
    return SourceBundle(
        documents=tuple(_document(s.title, s.text, s.url, s.dated) for s in in_order(sources))
    )


def twin_of(
    title: str, text: str, url: str, sources: Iterable[CampaignSource]
) -> CampaignSource | None:
    """The one of ``sources`` that says the same from the same place as a source with this
    title, text and address would, if there is one.

    The research tells the entries of its evidence apart by the text and by where it is from:
    the address, or the title where there is none. The day does not count. Two sources that are
    the same in both are one entry of a request.
    """
    new = _document(title, text, url)
    for source in sources:
        old = _document(source.title, source.text, source.url)
        if (old.source, old.content) == (new.source, new.content):
            return source
    return None


def _document(title: str, text: str, url: str, dated: date | None = None) -> SourceDocument:
    return SourceDocument(name=title, content=text, origin=url or "user", dated=dated)


def digest_of(sources: Iterable[CampaignSource]) -> str | None:
    """Identifies what the sources say, whatever their order. ``None`` without a source."""
    said = sorted(map(_said, sources))
    if not said:
        return None
    return hashlib.sha256(json.dumps(said).encode("utf-8")).hexdigest()[:16]


def _said(source: CampaignSource) -> tuple[str, str, str, str]:
    dated = source.dated.isoformat() if source.dated else ""
    return source.title, source.url, dated, source.text
