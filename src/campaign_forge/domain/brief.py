"""The optional fields of a campaign brief (ADR-058).

A brief that leaves them empty gives every agent exactly the text that it gave before they
existed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from .language import language_name

MAX_KEY_MESSAGES = 5
MAX_EXCLUSIONS = 10
MAX_BRIEF_ITEM_LEN = 200
MAX_DURATION_WEEKS = 52
#: Far above any campaign. A larger number is a typing mistake.
MAX_BUDGET = 1_000_000_000_000


class Objective(str, Enum):
    """The one thing a campaign is measured by. The brief's goal says it in words."""

    AWARENESS = "awareness"
    TRAFFIC = "traffic"
    LEADS = "leads"
    SALES = "sales"
    LOYALTY = "loyalty"


@dataclass(frozen=True)
class ObjectiveMeaning:
    """What an objective means for the agents that plan or ask people to act."""

    name: str
    #: What a campaign with this objective achieves.
    result: str
    #: Numbers that show it.
    measures: str
    #: What a text asks its reader to do.
    action: str


OBJECTIVES: dict[Objective, ObjectiveMeaning] = {
    Objective.AWARENESS: ObjectiveMeaning(
        "Awareness",
        "more people know the product",
        "reach, impressions, searches for the product name",
        "find out more",
    ),
    Objective.TRAFFIC: ObjectiveMeaning(
        "Website visits",
        "more people visit the website",
        "visits, click-through rate, cost per visit",
        "visit the website",
    ),
    Objective.LEADS: ObjectiveMeaning(
        "Leads",
        "people leave their contact details",
        "leads, conversion rate, cost per lead",
        "leave their contact details, for a trial, an offer or a demo that the brief names",
    ),
    Objective.SALES: ObjectiveMeaning(
        "Sales",
        "people place more orders",
        "orders, revenue, conversion rate, cost per order",
        "buy or order",
    ),
    Objective.LOYALTY: ObjectiveMeaning(
        "Repeat customers",
        "existing customers come back",
        "repeat orders, repeat purchase rate, unsubscribe rate",
        "buy again or come back",
    ),
}

Currency = Literal[
    "AED", "AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EGP", "EUR", "GBP", "HKD",
    "HUF", "IDR", "ILS", "INR", "JPY", "KRW", "MXN", "MYR", "NGN", "NOK", "NZD", "PHP",
    "PKR", "PLN", "RON", "RSD", "SAR", "SEK", "SGD", "THB", "TRY", "TWD", "UAH", "USD",
    "VND", "ZAR",
]  # fmt: skip


class Budget(BaseModel):
    """What the whole campaign may cost, in whole units of the currency."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    amount: int = Field(ge=1, le=MAX_BUDGET)
    currency: Currency

    def __str__(self) -> str:
        return money(self.amount, self.currency)


def money(amount: int, currency: str) -> str:
    """An amount for an English text: ``EUR 5,000``."""
    return f"{currency} {amount:,}"


def _one_line_each(value: object) -> object:
    """A list of short texts, each on one line, without blanks and repeats.

    One text with a line per entry works too, so that a brief can be written by hand, and
    ``None`` as for the other optional fields.
    """
    if value is None:
        return []
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, (list, tuple)):
        return value
    unique: dict[str, object] = {}
    for item in value:
        text = " ".join(item.split()) if isinstance(item, str) else item
        if text != "":
            unique.setdefault(str(text).casefold(), text)
    return list(unique.values())


_Item = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_BRIEF_ITEM_LEN)
]
#: What the texts must say. The app shows where each one is word for word.
KeyMessages = Annotated[
    list[_Item], BeforeValidator(_one_line_each), Field(max_length=MAX_KEY_MESSAGES)
]
#: What must not be said. Code looks for exactly these words in every text.
Exclusions = Annotated[
    list[_Item], BeforeValidator(_one_line_each), Field(max_length=MAX_EXCLUSIONS)
]
DurationWeeks = Annotated[int, Field(ge=1, le=MAX_DURATION_WEEKS)]


def duration_problem(weeks: int | None, start: date | None, end: date | None) -> str | None:
    """Why the duration in the brief and the days of the campaign do not agree, if both are
    given. The last day belongs to the campaign.

    People plan in whole weeks, so a difference of less than a week is none.
    """
    if weeks is None or start is None or end is None:
        return None
    days = (end - start).days + 1
    if abs(days - 7 * weeks) < 7:
        return None
    parts = [_count(n, unit) for n, unit in zip(divmod(days, 7), ("week", "day"), strict=True) if n]
    return (
        f"The campaign dates cover {' and '.join(parts)}, but the duration in the brief is "
        f"{_count(weeks, 'week')}. New texts follow the brief, not the dates."
    )


def _count(number: int, unit: str) -> str:
    return f"{number} {unit}" if number == 1 else f"{number} {unit}s"


#: The optional fields with their names in a prompt and in an export.
OPTION_LABELS: dict[str, str] = {
    "objective": "Main objective",
    "budget": "Budget",
    "duration_weeks": "Duration",
    "key_messages": "Key messages",
    "exclusions": "Must not be said",
    "language": "Language of the texts",
}


def option_text(name: str, value: object) -> str | list[str]:
    """The value of an optional field as text; a list stays a list, and "" means not set."""
    if isinstance(value, list):
        return [str(item) for item in value]
    if not value:
        return ""
    if isinstance(value, Objective):
        return OBJECTIVES[value].name
    if name == "duration_weeks":
        return f"{value} week{'' if value == 1 else 's'}"
    return language_name(str(value)) if name == "language" else str(value)
