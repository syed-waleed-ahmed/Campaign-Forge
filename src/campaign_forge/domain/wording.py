"""Finds a phrase word for word in a text, as a reader would recognise it."""

from __future__ import annotations

import re

_EDGES = " \t.,;:!?"
_APOSTROPHES = "['\u2019]"


def find_phrase(text: str, phrase: str) -> str | None:
    """The first place in ``text`` with the words of ``phrase``, exactly as written there.

    Only whole words count. Upper and lower case, the kind of apostrophe, line breaks and the
    punctuation around the phrase make no difference. Everything else does: a paraphrase is
    not found.
    """
    words = phrase.strip(_EDGES).split()
    if not words:
        return None
    body = r"\s+".join(re.sub(_APOSTROPHES, _APOSTROPHES, re.escape(word)) for word in words)
    match = re.search(rf"(?<!\w){body}(?!\w)", text, re.IGNORECASE)
    return match.group(0) if match else None
