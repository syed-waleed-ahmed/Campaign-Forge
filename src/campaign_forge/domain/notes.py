"""Something in a text that a person should check before it is published."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: Which check wrote the note: a risky phrase, words that the brief excludes, or a field in
#: another language than the brief asked for.
NoteSource = Literal["claim", "exclusion", "language"]
#: What can be wrong with a claim. ``targeting`` and ``other`` come only from a model.
SafetyCategory = Literal[
    "health",
    "finance",
    "environmental",
    "superlative",
    "price",
    "scarcity",
    "reviews",
    "targeting",
    "other",
]
#: Whether the word rules of a language run. ``off``: they are written, but no one who speaks
#: the language well has read them yet.
RuleState = Literal["on", "off", "none"]


@dataclass(frozen=True)
class TextNote:
    """A place in a deliverable and why to look at it. Advice: it never blocks a save."""

    source: NoteSource
    #: The field in the data, such as ``emails.1.body``.
    path: str
    #: The words the note is about, exactly as they are in the field.
    quote: str
    message: str
