"""How the rules of every language are written."""

from __future__ import annotations

import re
from collections.abc import Iterable

#: A number with its separators. It does not start inside of another one: a long row of digits
#: and points would be read again from each of them.
DIGITS = r"(?<!\d[.,])\d[\d.,]*+"
#: A sum of money with its sign or name, such as ``$40`` or ``40 euro``.
MONEY = rf"(?:[$\u20ac\u00a3]\s?\d[\d.,]*|{DIGITS}\s?(?:[$\u20ac\u00a3]|euros?|dollars?|pounds?))"


def any_of(phrases: Iterable[str]) -> re.Pattern[str]:
    """One pattern for all ``phrases``: whole words, in upper or lower case.

    A phrase is a regular expression with three signs of its own: a space is any space or line
    break, ``~`` is a hyphen, a space or nothing, and ``'`` is either kind of apostrophe. An
    optional space is ``\\s?``.
    """
    body = "|".join(phrases)
    for sign, meaning in ((" ", r"\s+"), ("~", r"[-\s]?"), ("'", "['\u2019]")):
        body = body.replace(sign, meaning)
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)
