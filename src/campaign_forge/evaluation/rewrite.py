"""Writes the new value of a fact into a text, in the notation the text has (ADR-048).

"now 29,90 \u20ac" becomes "now 35,00 \u20ac" and "from 1st March" becomes "from 5th April",
whatever notation the fact sheet uses. The result is read again and must mean the new value.
If it does not, or if the notation cannot take the value, there is no result, and the person
changes the text by hand.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..domain.facts import FactKind
from .figures import (
    DAY_FIRST,
    ISO_DAY,
    MONTH_FIRST,
    MONTH_YEAR,
    MONTHS,
    NUMERIC_DAY,
    SHORT_MONTHS,
    SHORT_WEEKDAYS,
    SINCE_YEAR,
    WEEKDAYS,
    Day,
    Figure,
    Part,
    agrees,
    find_figures,
    find_quantities,
    read_number,
    split_number,
)


@dataclass(frozen=True)
class Change:
    """What a value was in the fact sheet, and what it is now."""

    old: Part
    new: Part


def rewritten(
    text: str, figure: Figure, changes: Mapping[int, Change], *, whole: Figure
) -> str | None:
    """The words that take the place of ``figure`` in ``text``.

    Args:
        changes: The parts of the figure that have an old value, by their number.
        whole: The new value as the fact sheet has it.
    """
    if figure.kind is FactKind.DATE:
        new = _date(text, figure, changes)
    elif figure.unit == whole.unit or figure.unit & whole.unit:
        new = _numbers(figure, changes)
    else:
        new = None
    if new is None and figure.kind is FactKind.PRICE and len(figure.parts) == 1:
        new = whole.quote  # another currency, or 99 cents that are now 1.29 EUR
    if new is None or not _means(text, figure, new, changes):
        return None
    return new


def _means(text: str, figure: Figure, new: str, changes: Mapping[int, Change]) -> bool:
    """Whether the changed text reads as the new value, and all the rest as before."""
    find = find_figures if figure in find_figures(text) else find_quantities
    before = find(text)
    after = find(text[: figure.start] + new + text[figure.end :])
    at = before.index(figure)
    if len(after) != len(before) or len(after[at].parts) != len(figure.parts):
        return False
    others = [[f.key for i, f in enumerate(found) if i != at] for found in (before, after)]
    return others[0] == others[1] and all(
        agrees(part, changes[i].new) if i in changes else part.readings == figure.parts[i].readings
        for i, part in enumerate(after[at].parts)
    )


# --------------------------------------------------------------------------- #
# Numbers
# --------------------------------------------------------------------------- #
_OTHER = {".": ",", ",": "."}


def _numbers(figure: Figure, changes: Mapping[int, Change]) -> str | None:
    quote = figure.quote
    for i in sorted(changes, reverse=True):  # from the end, so that the places stay right
        part = figure.parts[i]
        start, end = part.start - figure.start, part.end - figure.start
        number = _number(figure.kind, part, changes[i].new)
        flat = re.match("[.,][-\u2013\u2014]", quote[end:])  # as in "29,-"
        if number is None or (flat and not number.isdigit()):
            return None
        quote = quote[:start] + number + quote[end:]
    return quote


def _number(kind: FactKind, old: Part, new: Part) -> str | None:
    (was,), (value,) = old.readings, new.readings
    assert isinstance(was, Decimal) and isinstance(value, Decimal)
    digits, times = split_number(old.text)
    money = kind is FactKind.PRICE
    factor = Decimal(1) if kind is FactKind.PERCENTAGE else was / read_number(digits)
    if factor < 1:  # cents
        cents = value / factor
        return _like(digits, cents, new.text, money=False) if cents in range(1, 100) else None
    scaled = value / factor
    if times and scaled >= 1 and scaled * 10 == int(scaled * 10):
        return _like(digits, scaled, new.text, money=False) + times
    return _like("" if times else digits, value, new.text, money=money)


def _like(sample: str, value: Decimal, written: str, *, money: bool) -> str:
    """``value`` with the marks of ``sample``, and those of the fact sheet where it has none."""
    decimal, group = _marks(sample)
    their_decimal, their_group = _marks(split_number(written)[0])
    decimal = decimal or _OTHER.get(group or "") or their_decimal
    decimal = decimal or _OTHER.get(their_group or "") or "."
    if group is None and not (sample and read_number(sample) >= 1000):
        group = _OTHER[decimal] if their_group == decimal else their_group
    places = max(0, -int(value.normalize().as_tuple().exponent))
    if money and (places or re.search(r"[.,]\d{1,2}$", sample)):
        places = max(places, 2)
    return f"{value:,.{places}f}".translate({ord(","): group or "", ord("."): decimal})


def _marks(number: str) -> tuple[str | None, str | None]:
    """The decimal mark and the mark between thousands, as far as ``number`` shows them."""
    marks = re.findall(r"\D", number)
    if not marks:
        return None, None
    tail = re.split(r"\D", number)[-1]
    if len(tail) == 3 and marks[-1] == marks[0]:
        return None, marks[-1]
    return marks[-1], marks[0] if marks[0] != marks[-1] else None


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #
#: Short days of the week in the other languages: the pattern of a date does not read them.
_SHORT_DAY_BEFORE = re.compile(
    r"(?i)\b(?:mo|di|mi|do|fr|sa|so|lun|mar|mer|gio|ven|sab|dom|jeu|sam|dim|jue|vie)\.?,?\s$"
)


def _date(text: str, figure: Figure, changes: Mapping[int, Change]) -> str | None:
    days = {i: day for i, change in changes.items() for day in _days(change.new)}
    if _SHORT_DAY_BEFORE.search(text[: figure.start]):
        return None
    quote = figure.quote
    if match := ISO_DAY.fullmatch(quote):
        day = days[0]
        return _swap(match, {"year": day.year, "month": day.month, "low": day.day}, width=2)
    if match := NUMERIC_DAY.fullmatch(quote):
        said = [d for d in _days(figure.parts[0]) if d in changes[0].old.readings]
        return _numeric(match, said, days[0])
    if match := DAY_FIRST.fullmatch(quote) or MONTH_FIRST.fullmatch(quote):
        return _named(match, days)
    if match := MONTH_YEAR.fullmatch(quote):
        month = _month_like(match["month"], days[0].month, dotted=False)
        return _swap(match, {"month": month, "year": days[0].year})
    match = SINCE_YEAR.fullmatch(quote)
    return _swap(match, {"year": days[0].year}) if match else None


def _days(part: Part) -> list[Day]:
    return [reading for reading in part.readings if isinstance(reading, Day)]


def _numeric(match: re.Match[str], said: Sequence[Day], new: Day) -> str | None:
    """01/03/2027: the old value tells which of the two is the month."""
    if len(said) != 1 or said[0].day == said[0].month or new.year is None:
        return None
    day_first = int(match["month"]) == said[0].month
    low, month = (new.day, new.month) if day_first else (new.month, new.day)
    year = new.year % 100 if len(match["year"]) == 2 else new.year
    width = min(len(match["low"]), len(match["month"]))
    return _swap(match, {"low": low, "month": month, "year": year}, width=width)


def _named(match: re.Match[str], days: Mapping[int, Day]) -> str | None:
    """A date with the name of the month: a day, or the first and the last one."""
    day = next(iter(days.values()))  # both ends are in the same month
    dotted = match["nth"] == "."
    month = _month_like(match["month"], day.month, dotted=dotted)
    groups: dict[str, str | int | None] = {"month": month}
    if match["high"] is not None and len(days) == 1 and month != match["month"]:
        return None  # one end of "1-14 March" moves to another month
    for i, name in ((0, "low"), (1, "high")):
        if i in days:
            groups[name] = days[i].day
            nth = "nth" if i == 0 else "high_nth"
            if match[nth] is not None:
                groups[nth] = _nth(match[nth], days[i].day or 0)
    if match["year"] is not None:
        groups["year"] = day.year
    if match["weekday"] is not None:
        groups["weekday"] = _weekday_like(match["weekday"], days.get(0, Day()))
    return _swap(match, groups)


def _nth(sample: str, day: int) -> str:
    if sample in (".", "\u00ba", "\u00b0"):
        return sample
    if sample.casefold() == "er":  # only the first has it: 1er mars, 5 mars
        return sample if day == 1 else ""
    return "th" if 10 < day < 20 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def _month_like(sample: str, month: int | None, *, dotted: bool) -> str | None:
    """The name of ``month`` in the language of ``sample``, or ``None`` if that is unclear."""
    if month is None:
        return None
    if sample in SHORT_MONTHS and sample != "May":
        return SHORT_MONTHS[month - 1]
    word = sample.casefold()
    languages = [
        name for name, names in MONTHS.items() if word in [other.casefold() for other in names]
    ]
    if dotted and "de" in languages:  # 1. April
        languages = ["de"]
    elif "en" in languages:
        languages = ["en"]
    found = {_case_like(sample, MONTHS[language][month - 1]) for language in languages}
    return found.pop() if len(found) == 1 else None


def _weekday_like(sample: str, day: Day) -> str | None:
    if day.year is None or day.month is None or day.day is None:
        return None
    number = date(day.year, day.month, day.day).weekday()
    word = sample.casefold()
    lists = (*WEEKDAYS.values(), SHORT_WEEKDAYS)
    names = next(names for names in lists if word in [name.casefold() for name in names])
    return _case_like(sample, names[number])


def _case_like(sample: str, word: str) -> str:
    if sample.isupper():
        return word.upper()
    return word.lower() if sample.islower() else word[0].upper() + word[1:]


def _swap(
    match: re.Match[str], groups: Mapping[str, str | int | None], *, width: int = 1
) -> str | None:
    """The match with other words in some of its groups."""
    text = match.group()
    for name in sorted(groups, key=match.start, reverse=True):
        value = groups[name]
        if value is None:
            return None
        start, end = match.start(name) - match.start(), match.end(name) - match.start()
        padded = max(width, 2 if text[start:end].startswith("0") else 1)
        text = (
            text[:start] + (value if isinstance(value, str) else f"{value:0{padded}}") + text[end:]
        )
    return text
