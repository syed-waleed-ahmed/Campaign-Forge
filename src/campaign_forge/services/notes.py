"""What code notices in a text: notes at the exact field, for the person who edits it.

They are computed whenever a text is read, so they always belong to the version on the page
and an edit cannot leave an old one behind. No model is called.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..agents.claims import checked_as
from ..agents.fields import content_fields, content_text
from ..agents.schemas import rule_flags
from ..domain.campaign import BriefDraft
from ..domain.notes import SafetyCategory, TextNote
from .text_check import brief_notes

_CLAIMS: dict[SafetyCategory, str] = {
    "health": "A health claim. It needs evidence, and in many countries a legal review.",
    "finance": "A promise about money. Check that you may make it.",
    "environmental": "A green claim. Say exactly what is meant, for the whole product or for a "
    "part of it, and keep the proof.",
    "superlative": "An absolute claim. Keep the proof, or say it less strongly.",
    "price": "A price reduction. Check it against the lowest price of the 30 days before. In the "
    "EU that price is shown next to it.",
    "scarcity": "A claim that time or stock is short. Check that it is true on the day you "
    "publish it.",
    "reviews": "A claim about customers, ratings or awards. Check that it is real and that you "
    "can show where it comes from.",
}


def notes_for(
    data: Mapping[str, Any], language: str | None = None, brief: BriefDraft | None = None
) -> list[TextNote]:
    """Every note on a deliverable, in the order of the text.

    ``language`` is the one the text was asked for. With the ``brief`` of its campaign there are
    also notes on what the brief excludes and on fields in another language.
    """
    fields = dict(content_fields(data))
    tag = checked_as(content_text(data), language)
    notes = [
        TextNote("claim", path, flag.quote, _CLAIMS.get(flag.category, flag.note))
        for path, text in fields.items()
        for flag in rule_flags("", text, tag)
    ]
    if brief is not None:
        notes += brief_notes(data, language, brief)
    order = {path: number for number, path in enumerate(fields)}
    return sorted(notes, key=lambda note: (order[note.path], fields[note.path].find(note.quote)))
