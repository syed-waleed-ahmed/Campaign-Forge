"""What code notices in a text: notes at the exact field, for the person who edits it.

They are computed whenever a text is read, so they always belong to the version on the page
and an edit cannot leave an old one behind. No model is called.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from ..agents.fields import content_fields
from ..agents.schemas import SafetyCategory, rule_flags
from ..domain.brand import BrandProfile, term_places
from ..domain.notes import TextNote
from ..evaluation.facts import FactSheet
from ..evaluation.placeholders import placeholder_note, placeholders_in

_CLAIMS: dict[SafetyCategory, str] = {
    "health": "A health claim. It needs evidence, and in many countries a legal review.",
    "finance": "A promise about money. Check that you may make it.",
    "environmental": "An environmental claim. Say exactly what is meant and keep the proof.",
    "superlative": "An absolute claim. Keep the proof, or say it less strongly.",
}


def notes_for(
    data: Mapping[str, Any],
    sheet: FactSheet | None = None,
    accepted: Collection[str] = (),
    *,
    brand: BrandProfile | None = None,
) -> list[TextNote]:
    """Every note on a deliverable, in the order of the text.

    With the ``brand`` of its campaign also those on words that the brand never uses. With
    the fact ``sheet`` also those on figures, on absolute properties and on gaps that nobody
    filled in, without the ones that a person ``accepted``.
    """
    fields = dict(content_fields(data))
    notes = [
        TextNote("claim", path, flag.quote, _CLAIMS.get(flag.category, flag.note))
        for path, text in fields.items()
        for flag in rule_flags("", sheet.without_claims(text) if sheet else text)
    ]
    if brand is not None:
        notes += [note for path, text in fields.items() for note in _banned(brand, path, text)]
    if sheet is not None:
        notes += sheet.notes(data, accepted)
        notes += [placeholder_note(path, gap) for path, gap in placeholders_in(data, accepted)]
    order = {path: number for number, path in enumerate(fields)}
    return sorted(notes, key=lambda note: (order[note.path], fields[note.path].find(note.quote)))


def _banned(brand: BrandProfile, path: str, text: str) -> list[TextNote]:
    """One note for each way in which the text writes a banned term."""
    return [
        TextNote("brand", path, quote, f'{brand.name} never uses "{term}".')
        for term in brand.banned_terms
        for quote in dict.fromkeys(term_places(text, term))
    ]
