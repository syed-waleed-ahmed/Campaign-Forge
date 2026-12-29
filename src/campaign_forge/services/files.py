"""Files for other programs: CSV, iCalendar and ZIP, written by code (ADR-057).

A text in them can come from a model or from anybody. It never becomes a formula, a field or
an entry of its own.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

#: What starts a formula in Excel, LibreOffice or Google Sheets, also in its wide form.
_FORMULA = tuple("=+-@\uff1d\uff0b\uff0d\uff20")
_CONTROLS = ("\t", "\r", "\n")
#: A formula in the middle of a cell. Excel separates cells with semicolons where the comma is
#: the decimal mark, so there it cuts a text such as "Nice; =1+1" in two. Signs that begin a
#: list, a hashtag or an amount are left alone: only ``=`` and a call of another program count.
#: Looked for once in each row of semicolons and spaces, which can be long.
_INNER_FORMULA_RE = re.compile(
    r"(?<![;\s])(?=\s*[;\t\r\n])([;\s]++)(?=[=\uff1d]\s*[\w\"'(+\-@$\[{]|[+\-@\uff0b\uff0d\uff20][^;\t\r\n]*\w\|\S)"
)
#: RFC 5545: a longer line is folded.
_LINE_OCTETS = 75


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def harmless(cell: str) -> str:
    """The cell with a ``'`` in front if a spreadsheet would run it.

    A cell that has such a mark already gets one more. So taking one away always gives the
    text back. A formula further inside gets a mark of its own.
    """
    text = cell.lstrip("'")
    risky = text.startswith(_CONTROLS) or text.lstrip().startswith(_FORMULA)
    start = len(cell) - len(cell.lstrip())
    cell = cell[:start] + _INNER_FORMULA_RE.sub(r"\1'", cell[start:])
    return f"'{cell}" if risky else cell


def csv_file(header: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    """A CSV file that Excel, LibreOffice and Google Sheets open with all its letters."""
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if value is None else harmless(str(value)) for value in row])
    # The mark at the start tells Excel that this is UTF-8.
    return out.getvalue().encode("utf-8-sig")


# --------------------------------------------------------------------------- #
# iCalendar (RFC 5545)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class CalendarEvent:
    """An entry for a whole day. It has no time, so no time zone can move it."""

    uid: str
    day: date
    summary: str
    description: str
    #: When anything in the entry last changed: the text, its day, its link, its approval.
    changed: datetime
    url: str = ""
    category: str = ""
    #: Further properties. Their names begin with ``X-``.
    extra: Mapping[str, str] = field(default_factory=dict)


def ics_file(name: str, events: Iterable[CalendarEvent]) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Campaign Forge//Campaign calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escaped(name)}",
    ]
    for event in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{_escaped(event.uid)}",
            f"DTSTAMP:{event.changed.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}",
            # A program updates an entry that it knows only if this number is higher. Programs
            # keep it in 32 bits, which minutes fit and seconds do not after 2038.
            f"SEQUENCE:{int(event.changed.timestamp()) // 60}",
            f"DTSTART;VALUE=DATE:{event.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{event.day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escaped(event.summary)}",
            f"DESCRIPTION:{_escaped(event.description)}",
            *([f"CATEGORIES:{_escaped(event.category)}"] if event.category else []),
            *([f"URL:{event.url}"] if event.url else []),
            # The day stays free: this is a reminder and no appointment.
            "TRANSP:TRANSPARENT",
            *(f"{key}:{_escaped(value)}" for key, value in event.extra.items()),
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return b"".join(_folded(line) for line in lines)


def _escaped(text: str) -> str:
    """A text as a value: on one line, and without a character that ends it."""
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    text = "\\n".join(text.splitlines())
    # Only control characters: others that show nothing can join the parts of an emoji.
    return "".join(c for c in text if c == "\t" or unicodedata.category(c) != "Cc")


def _folded(line: str) -> bytes:
    """The line in pieces of at most 75 octets, without cutting a letter in two."""
    pieces: list[bytes] = []
    piece = b""
    for letter in line:
        octets = letter.encode("utf-8")
        # Every piece after the first begins with the space that marks it.
        if len(piece) + len(octets) > _LINE_OCTETS - (1 if pieces else 0):
            pieces.append(piece)
            piece = b""
        piece += octets
    return b"\r\n ".join([*pieces, piece]) + b"\r\n"


# --------------------------------------------------------------------------- #
# ZIP
# --------------------------------------------------------------------------- #
def zip_file(files: Mapping[str, str], written: datetime) -> bytes:
    """Text files in one archive. The same files always give the same bytes."""
    moment = written.astimezone(timezone.utc)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            info = zipfile.ZipInfo(name, date_time=moment.timetuple()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text.encode("utf-8"))
    return out.getvalue()
