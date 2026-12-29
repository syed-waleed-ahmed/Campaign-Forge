"""What code notices in a text: notes at the exact field, for the person who edits it.

They are computed whenever a text is read, so they always belong to the version on the page
and an edit cannot leave an old one behind. No model is called.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from ..agents.claims import checked_as
from ..agents.fields import content_fields, content_text
from ..agents.parts import part_at
from ..agents.repeats import repeatable, repeats_in
from ..agents.schemas import rule_flags
from ..domain.brand import BrandProfile, term_places
from ..domain.campaign import BriefDraft
from ..domain.language import base_language
from ..domain.notes import SafetyCategory, TextNote
from ..evaluation.facts import FactSheet
from ..evaluation.placeholders import placeholder_note, placeholders_in
from .text_check import brief_notes, first_words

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
    data: Mapping[str, Any],
    sheet: FactSheet | None = None,
    accepted: Collection[str] = (),
    *,
    language: str | None = None,
    brief: BriefDraft | None = None,
    brand: BrandProfile | None = None,
) -> list[TextNote]:
    """Every note on a deliverable, in the order of the text.

    ``language`` is the one the text was asked for. With the fact ``sheet`` of its campaign
    there are also notes on figures, on absolute properties and on gaps that nobody filled in,
    without the ones that a person ``accepted``; with its ``brief`` also those on what the brief
    excludes and on fields in another language; with its ``brand`` also those on words that the
    brand never uses. An approved claim is no risky phrase, but the brief and the brand can still
    exclude its words. An item that says the same as an earlier one is always noted.
    """
    fields = dict(content_fields(data))
    tag = checked_as(content_text(data), language)
    notes = [
        TextNote("claim", path, flag.quote, _CLAIMS.get(flag.category, flag.note))
        for path, text in fields.items()
        for flag in rule_flags("", sheet.without_claims(text) if sheet else text, tag)
    ]
    if brief is not None:
        notes += brief_notes(data, language, brief)
    if brand is not None:
        notes += [note for path, text in fields.items() for note in _banned(brand, path, text)]
    notes += _repeats(data, brief, brand)
    if sheet is not None:
        notes += sheet.notes(data, accepted, english=base_language(tag) == "en")
        notes += [placeholder_note(path, gap) for path, gap in placeholders_in(data, accepted)]
    order = {path: number for number, path in enumerate(fields)}
    return sorted(notes, key=lambda note: (order[note.path], fields[note.path].find(note.quote)))


def _repeats(
    data: Mapping[str, Any], brief: BriefDraft | None, brand: BrandProfile | None
) -> list[TextNote]:
    brief = brief or BriefDraft()
    may_repeat = repeatable(brand, brief.product_name, brief.key_messages)
    return [
        TextNote(
            "repeat",
            repeat.path,
            first_words(part_at(data, repeat.path)),
            f"{repeat.message.capitalize()}, or nearly the same. Give it a point of its own.",
        )
        for repeat in repeats_in(data, may_repeat)
    ]


def _banned(brand: BrandProfile, path: str, text: str) -> list[TextNote]:
    """One note for each way in which the text writes a banned term."""
    return [
        TextNote("brand", path, quote, f'{brand.name} never uses "{term}".')
        for term in brand.banned_terms
        for quote in dict.fromkeys(term_places(text, term))
    ]
