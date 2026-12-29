"""Something in a text that a person should check before it is published."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: Which check wrote the note: a risky phrase, words that the brief excludes, a field in another
#: language than the brief asked for, a figure that no fact backs, a figure that is the old value
#: of a fact, an absolute property that no fact backs, a gap that nobody filled in, a word that
#: the brand never uses, or an item that says the same as an earlier one.
NoteSource = Literal[
    "claim",
    "exclusion",
    "language",
    "figure",
    "old_value",
    "property",
    "placeholder",
    "brand",
    "repeat",
]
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
    #: A person can mark it as right, and then it is not noted again.
    can_accept: bool = False
