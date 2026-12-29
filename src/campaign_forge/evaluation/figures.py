"""Finds the figures in a text and reads what they mean, whatever their notation (ADR-048).

"EUR 29", "29 euros" and "29,00 EUR" are one price; "1 March 2027" and "2027-03-01" are one
day. Found are prices, percentages, ratings, dates and large counts, because a wrong one of
these does harm and code can tell them apart from ordinary numbers. Everything else stays
silent: "3 reasons", "24/7", "keeps cold for 24 hours", a model number, a phone number, a web
address, a hashtag. "100%" is silent too: people say it without counting.

The words are those of English, with the most common ones of Italian, German, French and
Spanish. A number that is written as a word ("forty thousand riders") is not found.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..domain.facts import FactKind


@dataclass(frozen=True)
class Day:
    """A date as far as it is given: "March 2027" has no day, "1 March" no year."""

    year: int | None = None
    month: int | None = None
    day: int | None = None


Reading = Decimal | Day


@dataclass(frozen=True)
class Part:
    """One value of a figure, and every way to read it: 01/03/2027 is one of two days."""

    start: int
    end: int
    text: str
    readings: frozenset[Reading]


@dataclass(frozen=True)
class Figure:
    kind: FactKind
    start: int
    end: int
    #: The words of the figure, exactly as they are in the text. Read alone, they mean the same.
    quote: str
    #: One value, or the two ends of a range.
    parts: tuple[Part, ...]
    #: The currencies a price can be in, the scale of a rating, or the unit of a quantity.
    unit: frozenset[str] = frozenset()

    @property
    def key(self) -> str:
        """The same for the same value in another notation."""
        values = "-".join("|".join(sorted(map(_plain, part.readings))) for part in self.parts)
        return f"{self.kind.value}:{values}:{'|'.join(sorted(self.unit))}"


def agrees(text: Part, known: Part) -> bool:
    """Whether a text says what is known. It may say less of a date, but not more of it: for
    a launch in March 2027, "March" is right and "1 March 2027" is made up."""
    return any(
        all(said in (None, true) for said, true in zip(_day(r), _day(k), strict=True))
        if isinstance(r, Day) and isinstance(k, Day)
        else r == k
        for r in text.readings
        for k in known.readings
    )


def _day(day: Day) -> tuple[int | None, int | None, int | None]:
    return day.year, day.month, day.day


def _plain(reading: Reading) -> str:
    if isinstance(reading, Day):
        return "/".join(str(part or "") for part in (reading.year, reading.month, reading.day))
    return f"{reading.normalize():f}"


def _words(text: str) -> tuple[str, ...]:
    return tuple(text.split())


# --------------------------------------------------------------------------- #
# Numbers
# --------------------------------------------------------------------------- #
#: 48,000 and 48.000 and 48 000 and 48'000 (also with narrow and fixed spaces), 1.299,00,
#: 1,29,999 as in India, 29.90, 29,90, 29.
_GROUP = "[.,'\u2019 \u00a0\u202f]"
_NUM = (
    rf"(?:\d{{1,2}}(?:,\d{{2}})+,\d{{3}}(?!\d)"
    rf"|\d{{1,3}}(?:{_GROUP}\d{{3}}(?!\d))+(?:[.,]\d{{1,2}}(?!\d))?"
    r"|\d+(?:[.,]\d+)?)"
)
#: Nothing that makes the number a part of something else may stand before it.
_FREE = r"(?<![\w.,:/#&\x00])(?<!\w-)"
_DASH = "[-\u2013\u2014]"
_TO = rf"(?:{_DASH}|\s(?:to|bis)\s)"

_LETTER_TIMES = {"k": 1_000, "m": 1_000_000, "mn": 1_000_000, "b": 10**9, "bn": 10**9}
_WORD_TIMES = {
    1_000: "thousand|mila|tausend|mille|mil",
    1_000_000: "million|millions|milioni|milione|millionen|millones|mio",
    1_000_000_000: "billion|billions|miliardi|milliarden|milliards|mrd",
}
_TIMES_WORDS = "|".join(sorted("|".join(_WORD_TIMES.values()).split("|"), key=len, reverse=True))
#: "12mila" is one word in Italian.
_TIMES = rf"(?:(?:k|K|mn|m|M|bn|b|B)(?!\w)|(?:\s(?i:{_TIMES_WORDS})|(?i:mila))\b)"


def _times(text: str | None) -> int:
    word = (text or "").strip().casefold()
    if word in _LETTER_TIMES:
        return _LETTER_TIMES[word]
    return next((n for n, words in _WORD_TIMES.items() if word in words.split("|")), 1)


def read_number(text: str) -> Decimal:
    """The value of a number in any notation. Three digits after a mark are thousands."""
    digits = re.sub("['\u2019 \u00a0\u202f]", "", text)
    at = max(digits.rfind("."), digits.rfind(","))
    if at < 0:
        return Decimal(digits)
    whole, rest = re.sub("[.,]", "", digits[:at]), digits[at + 1 :]
    if len(rest) == 3 and whole.strip("0"):
        return Decimal(whole + rest)
    return Decimal(f"{whole}.{rest}")


def split_number(text: str) -> tuple[str, str]:
    """The digits of a number, and its "k" or " million"."""
    match = re.match(_NUM, text)
    return (match.group(), text[match.end() :]) if match else ("", "")


def _part(match: re.Match[str], number: str, times: str | None = None) -> Part:
    """The value of the group ``number``, with "k" or "million" from the group ``times``."""
    factor = match.group(times) if times else None
    end = match.end(times) if times and factor else match.end(number)
    value = read_number(match.group(number)) * _times(factor)
    start = match.start(number)
    return Part(start, end, match.string[start:end], frozenset({value}))


def _amount(part: Part) -> Decimal:
    (value,) = part.readings
    assert isinstance(value, Decimal)
    return value


def _span(match: re.Match[str], low: str, high: str, *times: str) -> tuple[Part, ...]:
    """The two ends of a range, or the last number if the first cannot be its start."""
    first = _part(match, low, times[0] if times else None)
    if match.group(high) is None:
        return (first,)
    second = _part(match, high, times[1] if times else None)
    return (first, second) if _amount(first) < _amount(second) else (second,)


# --------------------------------------------------------------------------- #
# Prices
# --------------------------------------------------------------------------- #
_DOLLARS = frozenset({"USD", "CAD", "AUD", "NZD", "SGD", "HKD"})
_SYMBOLS: dict[str, frozenset[str]] = {
    "US$": frozenset({"USD"}),
    "CA$": frozenset({"CAD"}),
    "C$": frozenset({"CAD"}),
    "AU$": frozenset({"AUD"}),
    "A$": frozenset({"AUD"}),
    "NZ$": frozenset({"NZD"}),
    "HK$": frozenset({"HKD"}),
    "S$": frozenset({"SGD"}),
    "R$": frozenset({"BRL"}),
    "$": _DOLLARS,
    "\u20ac": frozenset({"EUR"}),
    "\u00a3": frozenset({"GBP"}),
    "\u00a5": frozenset({"JPY", "CNY"}),
    "\u20b9": frozenset({"INR"}),
    "\u20a9": frozenset({"KRW"}),
    "\u20ba": frozenset({"TRY"}),
    "\u20aa": frozenset({"ILS"}),
    "\u20b4": frozenset({"UAH"}),
    "z\u0142": frozenset({"PLN"}),
    "K\u010d": frozenset({"CZK"}),
    "Rs.": frozenset({"INR", "PKR"}),
    "Rs": frozenset({"INR", "PKR"}),
    "kr": frozenset({"SEK", "NOK", "DKK"}),
}
#: Without TRY, because "TRY 2" is what an ad says.
_CODES = _words(
    "EUR USD GBP CHF CAD AUD NZD SGD HKD JPY CNY INR PKR SEK NOK DKK PLN CZK HUF RON BGN MXN "
    "BRL ZAR AED SAR ILS KRW UAH"
)
_CENTS = _DOLLARS | {"EUR"}
_MONEY_WORDS: dict[str, frozenset[str]] = {
    "euro": frozenset({"EUR"}),
    "euros": frozenset({"EUR"}),
    "dollar": _DOLLARS,
    "dollars": _DOLLARS,
    "cent": _CENTS,
    "cents": _CENTS,
    "centesimi": _CENTS,
    "pounds sterling": frozenset({"GBP"}),
    "rupees": frozenset({"INR", "PKR"}),
    "francs": frozenset({"CHF"}),
    "franken": frozenset({"CHF"}),
    "yen": frozenset({"JPY"}),
    "zloty": frozenset({"PLN"}),
    "kronor": frozenset({"SEK"}),
    "kroner": frozenset({"NOK", "DKK"}),
}
#: A price that names no currency can be in any.
_ANY = frozenset(_CODES) | {"TRY"}
_SYMBOL = "|".join(re.escape(s) for s in sorted(_SYMBOLS, key=len, reverse=True))
_CODE = "|".join(_CODES)
_MONEY_WORD = "|".join(sorted(_MONEY_WORDS, key=len, reverse=True))
#: As in "29,-".
_FLAT = rf"(?:[.,]{_DASH}(?!\d))?"

_PRICE_AFTER = re.compile(
    rf"(?<![\w$])(?P<unit>{_SYMBOL}|(?:{_CODE})(?![A-Za-z]))\s?(?P<low>{_NUM}){_FLAT}"
    rf"(?P<low_times>{_TIMES})?(?:{_TO}(?P<high>{_NUM})(?P<high_times>{_TIMES})?)?"
    rf"(?:\s?(?P<code>{_CODE})\b)?"
)
_PRICE_BEFORE = re.compile(
    rf"{_FREE}(?P<low>{_NUM}){_FLAT}(?P<low_times>{_TIMES})?"
    rf"(?:{_TO}(?P<high>{_NUM}){_FLAT}(?P<high_times>{_TIMES})?)?"
    rf"(?:[\s\u00a0\u202f-])?(?P<unit>{_SYMBOL}|{_CODE}|(?i:{_MONEY_WORD}))(?!\w)"
)
_PRICE_NAMED = re.compile(
    r"\b(?i:prices?|costs?|prezzo|costa|preis|kostet|prix|precio)(?i:\s(?:is|of|at))?\s?[:=]?\s?"
    rf"(?P<low>{_NUM})(?=\s*(?:[.,;!?)\n]|$))"
)


def _currencies(text: str) -> frozenset[str]:
    return _SYMBOLS.get(text) or _MONEY_WORDS.get(text.casefold()) or frozenset({text})


def _prices(text: str) -> Iterator[Figure]:
    for pattern in (_PRICE_AFTER, _PRICE_BEFORE):
        for match in pattern.finditer(text):
            unit = _currencies(match["unit"])
            code = match.groupdict().get("code")
            if code and code in unit:  # "$29 CAD" says which dollars
                unit = frozenset({code})
            parts = _span(match, "low", "high", "low_times", "high_times")
            if unit == _CENTS:
                parts = tuple(
                    Part(p.start, p.end, p.text, frozenset({_amount(p) / 100})) for p in parts
                )
            yield _figure(FactKind.PRICE, match, parts, unit)
        text = _hidden(text, pattern)
    for match in _PRICE_NAMED.finditer(text):
        yield _figure(FactKind.PRICE, match, (_part(match, "low"),), _ANY)


# --------------------------------------------------------------------------- #
# Percentages and ratings
# --------------------------------------------------------------------------- #
_PERCENT = re.compile(
    rf"{_FREE}(?P<low>{_NUM})(?:(?:\s?%)?{_TO}(?P<high>{_NUM}))?"
    r"\s?(?:%|(?i:percent|per\s?cento?|prozent|pour\scent|por\sciento|pct)\b)"
)


def _percentages(text: str) -> Iterator[Figure]:
    for match in _PERCENT.finditer(text):
        parts = tuple(_share(part) for part in _span(match, "low", "high"))
        yield _figure(FactKind.PERCENTAGE, match, parts)


def _share(part: Part) -> Part:
    """99.999 % is a share and not a hundred thousand percent."""
    if _amount(part) < 10_000:
        return part
    return Part(part.start, part.end, part.text, frozenset({_amount(part) / 1000}))


_STARS = "stars?|sterne|stelle|\u00e9toiles|estrellas|\u2605"
_SCALES = {"three": 3, "four": 4, "five": 5, "ten": 10}
_RATINGS = (
    re.compile(
        rf"(?i){_FREE}(?P<low>\d{{1,3}}(?:[.,]\d{{1,2}})?)"
        r"(?:\s?/\s?(?P<of>5|10)(?![\d/]|[.,]\d)"
        rf"|\s(?:out\sof|von|su|sur)\s(?P<of_word>\d{{1,3}}|{'|'.join(_SCALES)})\b)"
        rf"(?:[\s-](?:{_STARS})(?!\w))?"
    ),
    re.compile(rf"(?i){_FREE}(?P<low>\d[.,]\d)[\s-]?(?:{_STARS})(?!\w)"),
    # "5 stars" alone is what a page asks for, and "5-star service" is a way of speaking.
    re.compile(
        rf"(?i){_FREE}(?P<low>[1-5])[\s-]stars?"
        r"(?=\s(?:ratings?|reviews?|rated|average|on|from|by|across)\b)"
    ),
    re.compile(r"(?i)\A(?P<low>[1-5])[\s-]stars?\Z"),  # the words of the one above, alone
    re.compile(
        r"(?i)\b(?:rated|rating|ratings|score|average|valutat[oa]|bewertet\smit)"
        r"(?:\s(?:of|is|at))?\s?:?\s?(?P<low>\d[.,]\d)(?![\d%]|\s?%)"
    ),
)
#: "Email 2 out of 3" counts the emails.
_NEAR = 100
_COUNTED = re.compile(r"(?i)\b(?:part|step|day|week|email|lesson|chapter)\s$")


def _just_before(text: str, match: re.Match[str]) -> str:
    """The words before a number. With the whole text, a long one would take minutes."""
    return text[max(match.start() - _NEAR, 0) : match.start()]


def _ratings(text: str) -> Iterator[Figure]:
    for pattern in _RATINGS:
        for match in pattern.finditer(text):
            groups = match.groupdict()
            part = _part(match, "low")
            given = groups.get("of") or groups.get("of_word")
            if given is not None:
                scale = _SCALES.get(given.casefold()) or int(given)
            else:
                scale = 5 if _amount(part) <= 5 else 10
            if _amount(part) <= scale and not _COUNTED.search(_just_before(text, match)):
                yield _figure(FactKind.RATING, match, (part,), frozenset({str(scale)}))
        text = _hidden(text, pattern)


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #
#: The order says which language a word belongs to when it is in several.
MONTHS: dict[str, tuple[str, ...]] = {
    "en": _words(
        "January February March April May June July August September October November December"
    ),
    "it": _words(
        "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre "
        "dicembre"
    ),
    "de": _words(
        "Januar Februar M\u00e4rz April Mai Juni Juli August September Oktober November Dezember"
    ),
    "fr": _words(
        "janvier f\u00e9vrier mars avril mai juin juillet ao\u00fbt septembre octobre novembre "
        "d\u00e9cembre"
    ),
    "es": _words(
        "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
    ),
}
#: Of English only: "Mar" and "Set" are words elsewhere.
SHORT_MONTHS = _words("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec")
WEEKDAYS: dict[str, tuple[str, ...]] = {
    "en": _words("Monday Tuesday Wednesday Thursday Friday Saturday Sunday"),
    "it": _words(
        "luned\u00ec marted\u00ec mercoled\u00ec gioved\u00ec venerd\u00ec sabato domenica"
    ),
    "de": _words("Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag"),
    "fr": _words("lundi mardi mercredi jeudi vendredi samedi dimanche"),
    "es": _words("lunes martes mi\u00e9rcoles jueves viernes s\u00e1bado domingo"),
}
#: Also ordinary words: in lower case they are a month only next to a year.
_ALSO_WORDS = frozenset({"may", "march", "mar", "mayo"})
_MONTH_NUMBERS = {
    name.casefold(): number
    for names in (*MONTHS.values(), SHORT_MONTHS, ("",) * 8 + ("Sept",))
    for number, name in enumerate(names, 1)
    if name
}
_YEAR = r"(?:19|20)\d{2}(?!\d)"
#: In front of a date of any language, "Sat" is a day of the week.
SHORT_WEEKDAYS = _words("Mon Tue Wed Thu Fri Sat Sun")
_WEEKDAY = (
    "(?:(?P<weekday>"
    + "|".join(name for names in (*WEEKDAYS.values(), SHORT_WEEKDAYS) for name in names)
    + r")\.?,?\s(?:the\s|den\s|dem\s|le\s|el\s)?)?"
)


def written(day: date) -> str:
    """A day as people read it, whatever the language of the computer: 1 March 2027."""
    return f"{day.day} {MONTHS['en'][day.month - 1]} {day.year}"


def _alternatives(names: Iterable[str]) -> str:
    return "|".join(sorted(set(names), key=len, reverse=True))


_ANY_MONTH = _alternatives(_MONTH_NUMBERS)
_EN_MONTH = _alternatives(
    (*MONTHS["en"], *SHORT_MONTHS, "Sept", *(m.upper() for m in MONTHS["en"]))
)
_NTH = "st|nd|rd|th|er|\\.|\u00ba|\u00b0"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])(?!\d)"

DAY_FIRST = re.compile(
    rf"(?i)(?<![\w.,:/$\u20ac\u00a3\x00-]){_WEEKDAY}(?P<low>{_DAY})(?P<nth>{_NTH})?"
    rf"(?:\s?(?:{_DASH}|to|bis|al?)\s?(?P<high>{_DAY})(?P<high_nth>{_NTH})?)?"
    rf"\s(?:of\s|de\s)?(?P<month>{_ANY_MONTH})\b\.?(?:,?\s(?:de\s|del\s)?(?P<year>{_YEAR}))?"
)
MONTH_FIRST = re.compile(
    rf"(?<![\w-])(?i:{_WEEKDAY})(?P<month>{_EN_MONTH})\b\.?\s(?P<low>{_DAY})(?P<nth>st|nd|rd|th)?"
    rf"(?![\d%]|[.,:]\d|\s%)(?:\s?{_DASH}\s?(?P<high>{_DAY})(?P<high_nth>st|nd|rd|th)?)?"
    rf"(?:,?\s(?P<year>{_YEAR}))?"
)
MONTH_YEAR = re.compile(rf"(?i)\b(?P<month>{_ANY_MONTH})\b\.?,?\s(?:de\s|del\s)?(?P<year>{_YEAR})")
ISO_DAY = re.compile(
    r"(?<![\w-])(?P<year>(?:19|20)\d{2})([-/])(?P<month>\d{2})\2(?P<low>\d{2})(?![\w-])"
)
NUMERIC_DAY = re.compile(
    r"(?<![\w./-])(?P<low>\d{1,2})(?P<sep>[./-])(?P<month>\d{1,2})(?P=sep)"
    r"(?P<year>(?:19|20)\d{2}|\d{2})(?![\w/-]|\.\d)"
)
SINCE_YEAR = re.compile(
    rf"\b(?i:since|established(?:\sin)?|founded(?:\sin)?|est\.|dal|seit|depuis|desde)\s(?P<year>{_YEAR})"
)


def _dates(text: str) -> Iterator[Figure]:
    finders: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], tuple[Part, ...]]], ...] = (
        (ISO_DAY, _iso_day),
        (NUMERIC_DAY, _numeric_day),
        (DAY_FIRST, _named_days),
        (MONTH_FIRST, _named_days),
        (MONTH_YEAR, _month_or_year),
        (SINCE_YEAR, _month_or_year),
    )
    for pattern, read in finders:
        for match in pattern.finditer(text):
            if parts := read(match):
                yield _figure(FactKind.DATE, match, parts)
        text = _hidden(text, pattern)


def _whole(match: re.Match[str], *readings: Day) -> tuple[Part, ...]:
    real = frozenset(day for day in readings if _exists(day))
    return (Part(match.start(), match.end(), match.group(), real),) if real else ()


def _exists(day: Day) -> bool:
    lengths = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    month = day.month or 1
    return 1 <= month <= 12 and 1 <= (day.day or 1) <= lengths[month - 1]


def _iso_day(match: re.Match[str]) -> tuple[Part, ...]:
    return _whole(match, Day(int(match["year"]), int(match["month"]), int(match["low"])))


def _numeric_day(match: re.Match[str]) -> tuple[Part, ...]:
    first, second, year = match["low"], match["month"], match["year"]
    if len(year) == 2:  # 1.2.10 is a version, 01/02/27 is a date
        if match["sep"] != "/" or len(first) + len(second) < 4:
            return ()
        year = f"20{year}"
    return _whole(
        match, Day(int(year), int(second), int(first)), Day(int(year), int(first), int(second))
    )


def _named_days(match: re.Match[str]) -> tuple[Part, ...]:
    word, year = match["month"], match["year"]
    if year is None and _ordinary_word(word, match):
        return ()
    month = _MONTH_NUMBERS[word.casefold()]
    first = Day(int(year) if year else None, month, int(match["low"]))
    if match["high"] is None:
        return _whole(match, first)
    last = Day(first.year, month, int(match["high"]))
    days = (("low", first), ("high", last))
    return tuple(
        Part(match.start(group), match.end(group), match[group], frozenset({day}))
        for group, day in days
        if _exists(day)
    )


def _ordinary_word(word: str, match: re.Match[str]) -> bool:
    """ "It may", "a march", and also "May 3 winners": a verb, and what follows is counted."""
    if word.casefold() not in _ALSO_WORDS:
        return False
    after = match.string[match.end() : match.end() + _NEAR]
    return word.islower() or re.match(r"\s[a-z]{3,}s\b", after) is not None


def _month_or_year(match: re.Match[str]) -> tuple[Part, ...]:
    word = match.groupdict().get("month")
    return _whole(match, Day(int(match["year"]), _MONTH_NUMBERS[word.casefold()] if word else None))


# --------------------------------------------------------------------------- #
# Large counts
# --------------------------------------------------------------------------- #
_COUNTED_WORDS = _words(
    # English
    "customers clients users people members fans followers subscribers commuters travelers "
    "travellers riders hikers cyclists runners athletes photographers students teachers guests "
    "professionals leads teams "
    "companies businesses brands families households homes parents women men owners buyers "
    "shoppers readers reviews ratings testimonials orders sales downloads installs signups "
    "bottles units products stores shops cafes locations cities countries hotels restaurants "
    "trees "
    # Italian, German, French, Spanish
    "clienti utenti persone iscritti famiglie aziende recensioni ordini pendolari negozi "
    "ristoranti bottiglie paesi "
    "kunden nutzer menschen personen familien unternehmen bewertungen bestellungen flaschen "
    "utilisateurs personnes familles entreprises avis commandes "
    "clientes usuarios personas familias empresas pedidos"
)
_COUNT = re.compile(
    rf"{_FREE}(?P<low>{_NUM})(?P<low_times>{_TIMES})?(?P<plus>\+)?(?![\w%]|[.,:/]\d|-\w)"
    rf"(?P<noun>(?:\s[^\W\d_][\w'-]*){{0,2}}?\s(?i:{'|'.join(_COUNTED_WORDS)})\b)?"
)
#: The word that a plain number counts. "Pantone 3005, 7455 and four more" counts nothing.
_NEXT_WORD = re.compile(
    r"\s(?!(?i:and|or|is|in|at|on|to|for|with|e|o|und|oder|et|ou|y)\b)[^\W\d_][\w-]*"
)
#: Measures that have a thousand of something in the next one: 1000 ml is written as 1 l too.
_MEASURE = re.compile(r"\s?(?:ml|mm|mg|g|m|px|dpi|hz|rpm|x|\u00d7)\b", re.IGNORECASE)
#: What stands before a number that is a name.
_NAMED = re.compile(
    r"(?i)\b(?:iso|en|din|no\.|nr\.|model|version|article|art\.|code|series|suite|room)\s$"
)


def _counts(text: str) -> Iterator[Figure]:
    for match in _COUNT.finditer(text):
        digits, times, noun = match["low"], match["low_times"], match["noun"]
        after = max(match.end("low"), match.end("low_times"), match.end("plus"))
        rest = text[after : after + _NEAR]
        part = _part(match, "low", "low_times")
        value = _amount(part)
        if (
            value < 100
            or (digits.startswith("0") and value >= 1)
            or _MEASURE.match(rest)
            or _NAMED.search(_just_before(text, match))
        ):
            continue
        letters = times is not None and not times[0].isspace()  # "50k", but also "4K"
        end = match.end()
        if not (noun or match["plus"]):
            if value < 1000 or letters:
                continue
            if digits.isdigit() and times is None:
                word = _NEXT_WORD.match(rest)
                if word is None or 1900 <= value < 2100:  # a code, or a year
                    continue
                end += word.end()
        yield Figure(FactKind.NUMBER, match.start(), end, text[match.start() : end], (part,))


# --------------------------------------------------------------------------- #
# Small numbers with a unit
# --------------------------------------------------------------------------- #
_QUANTITY = re.compile(rf"{_FREE}(?P<low>{_NUM})[\s\u00a0-]?(?P<unit>[^\W\d_]{{1,30}})")
_UNITS = {"h": "hour", "hr": "hour", "hrs": "hour", "min": "minute", "mins": "minute"}


def find_quantities(text: str) -> list[Figure]:
    """Every number with the word behind it: "24 hours", "24-hour" and "24h" are one.

    Far too many to ask for a fact, so they are only compared with a value that changed.
    """
    found = []
    for match in _QUANTITY.finditer(_hidden(text, _NOT_TEXT)):
        word = match["unit"].casefold()
        unit = _UNITS.get(word) or (word[:-1] if len(word) > 3 and word.endswith("s") else word)
        found.append(_figure(FactKind.NUMBER, match, (_part(match, "low"),), frozenset({unit})))
    return found


# --------------------------------------------------------------------------- #
# All of them
# --------------------------------------------------------------------------- #
#: Web and email addresses, tags and names of accounts, merge fields, times and phone numbers.
#: An address starts only where its run of characters starts. From every character of a long
#: run, the search would take minutes.
_NOT_TEXT = re.compile(
    r"https?://\S+|\bwww\.\S+|(?<![\w.+-])[\w.+-]++@[\w-]++\.\w+|(?<!\w)[#@]\w+|\{\{?[^{}]*\}\}?"
    r"|\b\d{1,2}[:.]\d{2}\s?(?i:[ap]\.?m\b)|\b\d{1,2}:\d{2}(?::\d{2})?"
    r"|\+\d{1,3}[\s(-]\(?\d[\d\s()/-]{5,}\d|\b0\d{2,4}[\s/-]\d[\d\s/-]{3,}\d"
    r"|\(\d{3}\)\s?\d{3}-\d{4}|\b(?:1-)?\d{3}-\d{3}-\d{4}\b"
)


def find_figures(text: str) -> list[Figure]:
    """The figures of ``text`` that need a fact, in their order."""
    return [figure for figure in _all_figures(text) if not _is_all_of_it(figure)]


def read_value(kind: FactKind, value: str) -> list[Figure]:
    """The figures of ``kind`` in the value of a fact, also those that no text needs a fact for:
    "100%", or "24 hours"."""
    if kind is FactKind.RATING and re.fullmatch(r"\d{1,2}(?:[.,]\d{1,2})?", value):
        value += "/5" if read_number(value) <= 5 else "/10"
    figures = [figure for figure in _all_figures(value) if figure.kind is kind]
    if kind is FactKind.NUMBER and not figures:
        return find_quantities(value)
    return figures


def _all_figures(text: str) -> list[Figure]:
    found: list[Figure] = []
    rest = _hidden(text, _NOT_TEXT)
    # In this order: a year is not a count, and the 29 of "EUR 29" is not one either.
    for finder in (_dates, _prices, _percentages, _ratings, _counts):
        figures = list(finder(rest))
        found += figures
        rest = _without(rest, figures)
    return sorted(found, key=lambda figure: figure.start)


def _without(text: str, figures: Iterable[Figure]) -> str:
    """``text`` of the same length without the figures."""
    pieces, end = [], 0
    for figure in sorted(figures, key=lambda figure: figure.start):
        if figure.end > end:
            start = max(figure.start, end)
            pieces += [text[end:start], _BLANK * (figure.end - start)]
            end = figure.end
    return "".join([*pieces, text[end:]])


def _is_all_of_it(figure: Figure) -> bool:
    return figure.kind is FactKind.PERCENTAGE and all(_amount(p) == 100 for p in figure.parts)


_BLANK = "\x00"


def _hidden(text: str, pattern: re.Pattern[str]) -> str:
    """``text`` of the same length without what matches, so nothing else is found in it."""
    return pattern.sub(lambda match: _BLANK * len(match.group()), text)


def _figure(
    kind: FactKind,
    match: re.Match[str],
    parts: tuple[Part, ...],
    unit: frozenset[str] = frozenset(),
) -> Figure:
    return Figure(kind, match.start(), match.end(), match.group(), parts, unit)
