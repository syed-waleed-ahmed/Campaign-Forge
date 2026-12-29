"""Something in a text that a person should check before it is published."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: Which check wrote the note: a risky phrase, a figure that no fact backs, a figure that is
#: the old value of a fact, an absolute property that no fact backs, a gap that nobody filled
#: in, or a word that the brand never uses.
NoteSource = Literal["claim", "figure", "old_value", "property", "placeholder", "brand"]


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
