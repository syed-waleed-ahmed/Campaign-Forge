"""Reading user CSV files: which separator they use, and how they write numbers and dates.

Exports differ by country. An English file writes ``"1,234.50"`` and separates cells
with commas; a German or Italian one writes ``1.234,50`` and separates them with
semicolons. Both are read here, so a wrong guess never turns 12,50 into 1250. The same goes
for ``03/04/2026``: a file that does not show what comes first is not guessed at.
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections.abc import Iterable, Sequence
from datetime import date

#: Ordered: the comma wins a tie.
SEPARATORS = ",;\t|"

#: The line Excel understands as "this file is separated by ...".
_SEP_LINE_RE = re.compile(r"sep=(.)", re.IGNORECASE)
_NOISE_RE = re.compile(r"[\s$\u20ac\u00a3'\u2019]|usd|eur|gbp", re.IGNORECASE)
_SWAP = str.maketrans(",.", ".,")
#: Numbers whose point can only be a decimal point: 12.5, 1.2e3, 0.125, 1234.567, 1,234.50,
#: 1,234,567.
_POINT_DECIMAL_RE = re.compile(
    r"[+-]?(?:\d*\.(?!\d{3}$)\d+(?:e[+-]?\d+)?|0\.\d{3}|\d{4,}\.\d{3}"
    r"|\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:,\d{3}){2,})",
    re.IGNORECASE,
)
#: Groups of three: 1,234 (a thousands separator when the value is a whole number).
_GROUPED_RE = re.compile(r"[+-]?\d{1,3}(?:,\d{3})+")
#: No amount or count is longer than this.
MAX_NUMBER_CHARS = 40
#: 2026-12-31, 31/12/2026 or 31.12.2026. A time after it is left out, and so is its time zone:
#: a report counts by the day of its account, so that day is the one that is written.
_DAY_RE = re.compile(
    r"(\d{1,4})([-/.])(\d{1,2})\2(\d{1,4})(?:[T ]\d{1,2}:\d{2}.*)?", re.ASCII | re.DOTALL
)
_COMPACT_DAY_RE = re.compile(r"(\d{4})(\d{2})(\d{2})", re.ASCII)
_YEARS = range(2000, 2101)
#: Enough for a table with a hundred columns of numbers, each written in every way.
MAX_NOTATION_EXAMPLES = 400


class TooManyRowsError(ValueError):
    """A file has more rows than are read. ``rows`` is how many, without the header."""

    def __init__(self, rows: int) -> None:
        super().__init__(f"the file has {rows:,} rows")
        self.rows = rows


def read_table(text: str, max_rows: int | None = None) -> tuple[str, list[list[str]]]:
    """The separator of a CSV text, and its non-empty rows with trimmed cells.

    Args:
        text: the whole text.
        max_rows: how many rows below the header it may have.

    Raises:
        TooManyRowsError: if it has more. They are counted and not kept, so a file of a
            million short rows takes no memory.
        ValueError: if the text is not readable as CSV (an unclosed quote, say).
    """
    text = text.lstrip("\ufeff").strip("\r\n")
    first, _, rest = text.partition("\n")
    declared = _SEP_LINE_RE.fullmatch(first.strip("\r "))
    if declared:
        separator, text = declared.group(1), rest
    else:
        separator = max(SEPARATORS, key=lambda s: len(_cells(first, s)))
    try:
        reader = csv.reader(
            io.StringIO(text, newline=""), delimiter=separator, skipinitialspace=True
        )
        rows: list[list[str]] = []
        count = 0
        for row in reader:
            cells = [cell.strip() for cell in row]
            if any(cells):
                count += 1
                if max_rows is None or count <= max_rows + 1:
                    rows.append(cells)
    except csv.Error as exc:
        raise ValueError(f"not a readable CSV: {exc}") from exc
    if len(rows) < count:
        raise TooManyRowsError(count - 1)
    return separator, rows


def _cells(line: str, separator: str) -> list[str]:
    try:
        return next(csv.reader([line], delimiter=separator), [])
    except csv.Error:
        return []


def table_line(cells: Iterable[str], separator: str) -> str:
    """One CSV line; a cell that contains the separator or a quote stays one cell."""
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=separator, lineterminator="\n").writerow(cells)
    return buffer.getvalue()


def _marks(cell: str, pattern: re.Pattern[str]) -> list[str]:
    """The decimal marks with which ``cell`` fits ``pattern``."""
    text = _NOISE_RE.sub("", cell)
    return [m for m, t in ((".", text), (",", text.translate(_SWAP))) if pattern.fullmatch(t)]


def notation_examples(rows: Iterable[Sequence[str]], columns: int) -> tuple[tuple[int, str], ...]:
    """The cells that show how ``rows`` write numbers, as (column index, cell).

    Only the first cell of each kind per column, and never more than
    :data:`MAX_NOTATION_EXAMPLES`, so the result stays small. Which columns
    hold numbers, and which of them only whole ones, is known to the caller of
    :func:`decimal_mark`.
    """
    found: dict[tuple[int, int, str], str] = {}
    for row in rows:
        for column, cell in enumerate(row[:columns]):
            if len(cell) > MAX_NUMBER_CHARS or ("." not in cell and "," not in cell):
                continue
            for kind, pattern in enumerate((_POINT_DECIMAL_RE, _GROUPED_RE)):
                for mark in _marks(cell, pattern):
                    found.setdefault((column, kind, mark), cell)
    examples = dict.fromkeys((key[0], cell) for key, cell in found.items())
    return tuple(examples)[:MAX_NOTATION_EXAMPLES]


def decimal_mark(numbers: Sequence[str], whole: Sequence[str], separator: str) -> str:
    """The decimal mark of a file, ``"."`` or ``","``.

    Args:
        numbers: every numeric cell of the file.
        whole: those that can only be whole numbers, where 1.234 is 1234.
        separator: the file's cell separator. It decides when no number does.

    Raises:
        ValueError: if the file writes numbers in both ways.
    """
    seen: dict[str, str] = {}
    for cells, pattern in ((numbers, _POINT_DECIMAL_RE), (whole, _GROUPED_RE)):
        for cell in cells:
            for mark in _marks(cell, pattern):
                seen.setdefault(mark, cell)
    if len(seen) == 2:
        raise ValueError(f"numbers are written in two ways ({seen[',']} and {seen['.']}); use one")
    if seen:
        return next(iter(seen))
    return "," if separator == ";" else "."


def parse_number(cell: str, mark: str = ".") -> float:
    """The value of a cell such as ``$1,234.50`` or, with ``mark=","``, ``1.234,50 EUR``.

    Raises:
        ValueError: if it is not a finite number.
    """
    text = _NOISE_RE.sub("", cell)
    if mark == ",":
        text = text.translate(_SWAP)
    try:
        # Python would read 1_000 as a thousand. No export writes that.
        value = math.nan if "_" in text else float(text.replace(",", ""))
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ValueError(f"{cell!r} is not a number")
    return value


def parse_whole_number(cell: str, mark: str = ".") -> int:
    """A count such as ``1,234`` or ``1.234``; both are 1234, whatever the decimal mark.

    Raises:
        ValueError: if it is not a whole number.
    """
    text = _NOISE_RE.sub("", cell)
    if _GROUPED_RE.fullmatch(text) or _GROUPED_RE.fullmatch(text.translate(_SWAP)):
        return int(re.sub(r"[.,]", "", text))
    value = parse_number(cell, mark)
    if not value.is_integer():
        raise ValueError(f"{cell!r} is not a whole number")
    return int(value)


class UnclearDatesError(ValueError):
    """The dates of a file can be read in two ways. ``example`` is one of them."""

    def __init__(self, example: str) -> None:
        super().__init__(f"{example} can be read as day and month or as month and day")
        self.example = example


def day_comes_first(cells: Iterable[str]) -> bool:
    """Whether a file writes ``31/12/2026`` and not ``12/31/2026``.

    Only dates with ``/`` or ``-`` and the year at the end leave it open. The first of them
    with a number over 12 decides for all.

    Raises:
        UnclearDatesError: if there are such dates and none of them decides.
        ValueError: if the file writes dates in both ways.
    """
    seen: dict[bool, str] = {}
    unclear = None
    for cell in cells:
        match = _DAY_RE.fullmatch(cell.strip())
        if match is None or match[2] == "." or len(match[1]) > 2:
            continue
        first, second = int(match[1]), int(match[3])
        day = cell.strip()[: match.end(4)]  # anything can follow the time, at any length
        if first > 12 or second > 12:
            seen.setdefault(first > 12, day)
        elif first != second:
            unclear = unclear or day
    if len(seen) == 2:
        raise ValueError(f"dates are written in two ways ({seen[True]} and {seen[False]}); use one")
    if seen:
        return next(iter(seen))
    if unclear:
        raise UnclearDatesError(unclear)
    return True


def parse_day(cell: str, day_first: bool) -> date:
    """The day of a cell such as ``2026-12-31``, ``20261231``, ``31.12.2026`` or ``12/31/2026``.

    Raises:
        ValueError: if it is not a date with a year of four digits.
    """
    text = cell.strip()
    if compact := _COMPACT_DAY_RE.fullmatch(text):
        year, month, day = (int(part) for part in compact.groups())
    elif match := _DAY_RE.fullmatch(text):
        first, second, third = match[1], int(match[3]), match[4]
        if len(first) == 4 and len(third) <= 2:
            year, month, day = int(first), second, int(third)
        elif len(first) <= 2 and len(third) == 4:
            year = int(third)
            swap = day_first or match[2] == "."
            day, month = (int(first), second) if swap else (second, int(first))
        else:
            raise ValueError(f"{cell!r} needs a year with four digits")
    else:
        raise ValueError(f"{cell!r} is not a date such as 2026-12-31")
    if year not in _YEARS:
        raise ValueError(f"{cell!r} is not a year between {_YEARS[0]} and {_YEARS[-1]}")
    try:
        return date(year, month, day)
    except ValueError:
        raise ValueError(f"{cell!r} is not a day of the calendar") from None
