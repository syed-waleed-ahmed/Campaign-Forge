"""What code notices in a text: notes at the exact field, for the person who edits it.

They are computed whenever a text is read, so they always belong to the version on the page
and an edit cannot leave an old one behind. No model is called.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..agents.fields import content_fields
from ..agents.schemas import SafetyCategory, rule_flags
from ..domain.notes import TextNote

_CLAIMS: dict[SafetyCategory, str] = {
    "health": "A health claim. It needs evidence, and in many countries a legal review.",
    "finance": "A promise about money. Check that you may make it.",
    "environmental": "An environmental claim. Say exactly what is meant and keep the proof.",
    "superlative": "An absolute claim. Keep the proof, or say it less strongly.",
}


def notes_for(data: Mapping[str, Any]) -> list[TextNote]:
    """Every note on a deliverable, in the order of the text."""
    return [
        TextNote("claim", path, flag.quote, _CLAIMS.get(flag.category, flag.note))
        for path, text in content_fields(data)
        for flag in sorted(rule_flags("", text), key=lambda flag: text.find(flag.quote))
    ]
