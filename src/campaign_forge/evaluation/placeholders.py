"""Finds gaps that nobody filled in: "[City]", "{first_name}", "TBD", "www.example.com"
(ADR-049).

A gap in brackets can be there on purpose, because the tool that sends an email fills it in.
Code cannot know that, so a person can say it, once for the whole campaign. The other words
are never on purpose.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from ..domain.notes import TextNote
from .facts import published_fields

#: {first_name}, {{ contact.name }}, {LOCATION(City):town}, *|FNAME|*, %FIRSTNAME%, [[name]].
_BRACES = (
    r"\{\{[^{}\n]{1,80}\}\}|\{[^{}\n]{1,80}\}|\*\|[^|\n]{1,80}\|\*|%[A-Z][A-Z_]{2,40}%"
    r"|\[\[[^\[\]\n]{1,80}\]\]"
)
#: [City]. Not [1], not [x], not the text of a Markdown link.
_BRACKETS = r"\[(?=[^\[\]\n]*[^\W\d_]{2})[^\[\]\n]{1,80}\](?!\()"
_FIELD = re.compile(rf"(?:{_BRACES}|{_BRACKETS})")
_FIELD_IN_A_SCRIPT = re.compile(_BRACES)
_NEVER_MEANT = re.compile(
    r"\b(?:TBD|TBC|TODO|FIXME|XX+)\b|(?i:\blorem\sipsum\b)"
    r"|(?i:(?:(?:https?://|(?<![\w.-]))(?:(?!example\.(?:com|org|net)\b)[\w-]++\.)*+)?"
    r"example\.(?:com|org|net)\b(?:/\S*)?)"
    r"|(?i:(?:https?://)?(?:www\.)?your-?(?:company|domain|website|site|brand|store|shop|link)"
    r"\.[a-z]{2,}\b)"
    r"|(?i:\binsert\s(?:\w+\s){1,3}here\b)"
)
#: In brackets, and still no merge field: [TBD], [Customer quote to be supplied].
_GAP = re.compile(rf"{_NEVER_MEANT.pattern}|(?i:\bto\sbe\s\w+ed\b)")


@dataclass(frozen=True)
class Placeholder:
    start: int
    end: int
    quote: str
    #: It may be a merge field, which another tool fills in.
    field: bool

    @property
    def key(self) -> str:
        return f"field:{self.quote.casefold()}"


def find_placeholders(text: str, *, script: bool = False) -> list[Placeholder]:
    """The gaps in ``text``. In a video ``script``, square brackets hold directions."""
    found = [
        Placeholder(m.start(), m.end(), m.group(), field=not _GAP.search(m.group()))
        for m in (_FIELD_IN_A_SCRIPT if script else _FIELD).finditer(text)
    ]
    for m in _NEVER_MEANT.finditer(text):
        if not any(p.start < m.end() and m.start() < p.end for p in found):  # [TBD] is one gap
            found.append(Placeholder(m.start(), m.end(), m.group(), field=False))
    return sorted(found, key=lambda placeholder: placeholder.start)


def placeholders_in(
    data: Mapping[str, Any], accepted: Collection[str] = ()
) -> Iterator[tuple[str, Placeholder]]:
    """The gaps in a deliverable that a person did not accept, each with its field."""
    for path, text in published_fields(data):
        for placeholder in find_placeholders(text, script=_is_script(data, path)):
            if placeholder.key not in accepted:
                yield path, placeholder


def _is_script(data: Mapping[str, Any], path: str) -> bool:
    list_name, _, rest = path.partition(".")
    number, _, field = rest.partition(".")
    if field != "content" or not number.isdigit():
        return False
    piece = data[list_name][int(number)]
    return isinstance(piece, Mapping) and piece.get("format") == "video_script"


def placeholder_note(path: str, placeholder: Placeholder) -> TextNote:
    if placeholder.field:
        message = "Nobody filled this in. If your email or ad tool does it, mark it as a field."
    else:
        message = "Nobody filled this in."
    return TextNote("placeholder", path, placeholder.quote, message, can_accept=placeholder.field)
