"""The launch check: what embarrasses when a campaign goes live, found by code (ADR-049).

Every finding names the text and the field. The check blocks nothing by itself: a person can
go live with open findings and says why. A rule that cannot be checked says so instead of
passing.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from ..agents.brand_rules import CheckedText, RuleResult, check_rules
from ..agents.schemas import EMAIL_KIND, SOCIAL_KIND
from ..domain.brand import BrandProfile
from ..domain.campaign import CampaignDates, Setting
from ..domain.facts import FactKind
from .facts import FactSheet, property_note, published_fields
from .figures import Day, Figure, written
from .placeholders import placeholder_note, placeholders_in

RuleId = Literal[
    "approved",
    "current",
    "complete",
    "limits",
    "figures",
    "prices",
    "properties",
    "links",
    "dates",
    "brand",
]
#: The words are a list, and it is English: the name says so, because "passed" would not.
_PROPERTIES = 'English words such as "leak-proof" or "certified" have a source'
_NO_ENGLISH = "None of the texts is in English."
_URL = re.compile(
    r"(?i)\bhttps?://|\bwww\.|(?<![a-z0-9_-])[a-z0-9-]++\.(?:com|org|net|eu|it|de|fr|es|io|co|shop)/"
)


@dataclass(frozen=True)
class LaunchText:
    """The newest version of a text that people will read."""

    id: str
    title: str
    kind: str
    data: Mapping[str, Any]
    approved: bool
    outdated_by: tuple[Setting, ...]
    english: bool = True
    #: The figures, properties and fields that a person marked as right in it.
    accepted: frozenset[str] = frozenset()
    #: How much people see of a field that can be cut off, by its place.
    shown: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class LaunchFinding:
    text_id: str
    title: str
    #: The field, such as ``variants.1.headline``. Empty: the text as a whole.
    path: str
    #: The words in the field. Empty: the field as a whole.
    quote: str
    message: str


@dataclass(frozen=True)
class LaunchRule:
    id: RuleId
    name: str
    findings: tuple[LaunchFinding, ...] = ()
    #: Why this could not be checked.
    unchecked: str | None = None

    @property
    def status(self) -> Literal["passed", "findings", "not_checked"]:
        if self.findings:
            return "findings"
        return "not_checked" if self.unchecked else "passed"


@dataclass(frozen=True)
class LaunchCheck:
    rules: tuple[LaunchRule, ...]

    @property
    def open_points(self) -> int:
        return sum(len(rule.findings) for rule in self.rules)

    def digest(self) -> str:
        """Identifies what the check says, so nobody goes live on an older result."""
        content = json.dumps([asdict(rule) for rule in self.rules], sort_keys=True)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def check_launch(
    texts: Sequence[LaunchText], sheet: FactSheet, dates: CampaignDates
) -> LaunchCheck:
    """Check the texts of a campaign against each other, its fact sheet and its dates."""
    prices: list[LaunchFinding] = []
    figures: list[LaunchFinding] = []
    properties: list[LaunchFinding] = []
    for text in texts:
        for path, value in published_fields(text.data):
            for item in sheet.properties(value, text.accepted, english=text.english):
                message = property_note(path, item).message
                properties.append(_finding(text, path, item.quote, message))
            for finding in sheet.check(value, text.accepted):
                note = sheet.note(path, finding)
                found = _finding(text, note.path, note.quote, note.message)
                kind = finding.figure.kind if finding.figure else FactKind.CLAIM
                (prices if kind is FactKind.PRICE else figures).append(found)
    prices += _other_prices(texts, sheet)
    return LaunchCheck(
        (
            LaunchRule(
                "approved",
                "Every text is approved",
                tuple(_finding(t, "", "", "Not approved.") for t in texts if not t.approved),
            ),
            LaunchRule(
                "current",
                "No text is out of date",
                tuple(_finding(t, "", "", _changed(t.outdated_by)) for t in texts if t.outdated_by),
            ),
            LaunchRule("complete", "Nothing is left to fill in", tuple(_gaps(texts))),
            LaunchRule(
                "limits",
                "Texts fit where they are shown",
                tuple(f for t in texts for f in _long(t)),
            ),
            LaunchRule("prices", "One price everywhere", tuple(prices)),
            LaunchRule("figures", "Every other figure has a source", tuple(figures)),
            LaunchRule(
                "properties",
                _PROPERTIES,
                tuple(properties),
                unchecked=None if any(text.english for text in texts) else _NO_ENGLISH,
            ),
            _links(texts),
            _dates(texts, sheet, dates),
        )
    )


def check_brand(texts: Sequence[LaunchText], brand: BrandProfile | None) -> LaunchRule:
    """Whether the texts keep the words and the required sentences of the campaign's brand.
    ``None``: it was deleted."""
    name = "The words and sentences of the brand are kept"
    if brand is None:
        return LaunchRule("brand", name, unchecked="The brand of this campaign was deleted.")
    by_id = {text.id: text for text in texts}
    results = check_rules(brand, [CheckedText(t.id, t.kind, t.data) for t in texts])
    return LaunchRule(
        "brand",
        name,
        tuple(
            _finding(by_id[place.text], place.path, place.quote, _broken(result, brand))
            for result in results
            if result.status == "broken"
            for place in result.places
        ),
    )


def _broken(result: RuleResult, brand: BrandProfile) -> str:
    if result.kind == "banned_term":
        return f'{brand.name} never uses "{result.rule}".'
    return f'This sentence is missing: "{result.rule}"'


def _changed(settings: tuple[Setting, ...]) -> str:
    return f"The {' and the '.join(settings)} changed after this text was written."


def _finding(text: LaunchText, path: str, quote: str, message: str) -> LaunchFinding:
    return LaunchFinding(text.id, text.title, path, quote, message)


def _gaps(texts: Iterable[LaunchText]) -> Iterator[LaunchFinding]:
    for text in texts:
        for path, placeholder in placeholders_in(text.data, text.accepted):
            note = placeholder_note(path, placeholder)
            yield _finding(text, path, note.quote, note.message)


def _long(text: LaunchText) -> Iterator[LaunchFinding]:
    """Texts that are cut off where people see them. A longer one than a platform accepts
    cannot be saved, so it is not here."""
    for path, value in published_fields(text.data):
        most = text.shown.get(path)
        if most is not None and len(value) > most:
            message = f"{len(value)} characters. After about {most} it is cut off."
            yield _finding(text, path, "", message)


def _other_prices(texts: Iterable[LaunchText], sheet: FactSheet) -> Iterator[LaunchFinding]:
    """Prices of the brief in texts, although the fact sheet has others: one of them is old,
    or the fact sheet is not complete."""
    if not sheet.has(FactKind.PRICE):
        return
    for text in texts:
        for path, figure in _figures(text, sheet, FactKind.PRICE):
            message = "Only the brief has this price. The fact sheet has another one."
            yield _finding(text, path, figure.quote, message)


def _figures(text: LaunchText, sheet: FactSheet, kind: FactKind) -> Iterator[tuple[str, Figure]]:
    """The figures of one kind that only the brief backs."""
    for path, value in published_fields(text.data):
        for figure in sheet.from_brief(value, text.accepted):
            if figure.kind is kind:
                yield path, figure


def _links(texts: Iterable[LaunchText]) -> LaunchRule:
    """Whether every email has a web address, if one has. A call to action is always there:
    without one, the text cannot be saved."""
    name = "Every email has its link"
    emails = [
        (text, number, bool(_URL.search(f"{email['body']} {email['call_to_action']}")))
        for text in texts
        if text.kind == EMAIL_KIND
        for number, email in enumerate(text.data["emails"])
    ]
    if emails and not any(linked for _, _, linked in emails):
        return LaunchRule(
            "links",
            name,
            unchecked="No email has a web address. Set the link of each button in your email tool.",
        )
    return LaunchRule(
        "links",
        name,
        tuple(
            _finding(
                text, f"emails.{number}.body", "", "No web address, but other emails have one."
            )
            for text, number, linked in emails
            if not linked
        ),
    )


def _dates(texts: Sequence[LaunchText], sheet: FactSheet, dates: CampaignDates) -> LaunchRule:
    """Whether posts, emails and the dates in the texts are inside the campaign."""
    name = "Everything happens during the campaign"
    if dates.start is None or dates.end is None:
        return LaunchRule("dates", name, unchecked="Enter the first and the last day.")
    found = []
    for text in texts:
        for path, day in _send_days(text):
            moment = dates.start + timedelta(days=day)
            if moment > dates.end:
                message = f"This is on {written(moment)}, after the last day of the campaign."
                found.append(_finding(text, path, "", message))
        for path, figure in _figures(text, sheet, FactKind.DATE):
            if _outside(figure, dates.start, dates.end):
                message = f"The campaign is from {written(dates.start)} to {written(dates.end)}."
                found.append(_finding(text, path, figure.quote, message))
    return LaunchRule("dates", name, tuple(found))


def _send_days(text: LaunchText) -> Iterator[tuple[str, int]]:
    """Each post and email with the days that pass before it."""
    if text.kind == SOCIAL_KIND:
        for number, post in enumerate(text.data["posts"]):
            yield f"posts.{number}.day", post["day"] - 1  # the first day is day 1
    elif text.kind == EMAIL_KIND:
        for number, email in enumerate(text.data["emails"]):
            yield f"emails.{number}.send_day", email["send_day"]  # the first one is day 0


def _outside(figure: Figure, start: date, end: date) -> bool:
    """Whether a full date is not in the campaign. "Since 1998" and "in March" are no days."""
    for part in figure.parts:
        for reading in part.readings:
            if not isinstance(reading, Day) or reading.month is None or reading.day is None:
                return False
            years = range(start.year, end.year + 1) if reading.year is None else (reading.year,)
            if any(start <= day <= end for y in years if (day := _day(y, reading))):
                return False
    return True


def _day(year: int, reading: Day) -> date | None:
    try:
        return date(year, reading.month or 1, reading.day or 1)
    except ValueError:  # 29 February
        return None
