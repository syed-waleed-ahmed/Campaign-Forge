"""What a campaign achieved, as far as the user has imported it (ADR-056).

A number that a file does not have is ``None`` everywhere, never 0: nobody measured it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

#: What is counted. Everything else is computed from these.
Measure = Literal["impressions", "clicks", "conversions", "spend", "revenue"]
MEASURES: tuple[Measure, ...] = get_args(Measure)
#: What a target can be set for.
Metric = Literal[
    "impressions",
    "clicks",
    "conversions",
    "spend",
    "revenue",
    "ctr",
    "cvr",
    "cpc",
    "cpa",
    "roas",
]
METRICS: tuple[Metric, ...] = get_args(Metric)
#: Targets that are met by staying at or below them.
COSTS: frozenset[Metric] = frozenset({"spend", "cpc", "cpa"})


@dataclass(frozen=True)
class Counts:
    """The measured numbers of one row, or of many rows added up."""

    impressions: int | None = None
    clicks: int | None = None
    conversions: float | None = None
    spend: float | None = None
    revenue: float | None = None


@dataclass(frozen=True, kw_only=True)
class PerformanceRow(Counts):
    """One row of an import: what a channel, or one text in it, did on one day."""

    day: date
    channel: str
    #: The ``utm_content`` of the link, which names a text and its version. Empty without one.
    tag: str = ""


@dataclass(frozen=True, kw_only=True)
class Summed(Counts):
    """The rows of one channel, day or text together.

    A number that only some of the rows have is ``None``: a sum of them would look like the
    whole, and a rate would divide things that do not belong together.
    """

    name: str
    rows: int
    channels: int
    #: The sums of only those rows that have the number. No number is below 0, so where the
    #: sum itself is ``None``, this is a lower limit for it.
    known: Counts


class PerformanceImport(BaseModel):
    """One imported file. Its rows cannot be changed; the import can only be deleted."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    #: Counts up in a campaign. For the same day and channel, the highest number counts.
    number: int = Field(ge=1)
    name: str
    rows: int
    #: How many of the rows no newer import replaces.
    counted: int
    #: Rows of the file that could not be read and are not in the numbers.
    skipped: int
    first_day: date
    last_day: date
    created_at: datetime


class Measurement(BaseModel):
    """What the user wants to reach, and where the links of the campaign lead."""

    model_config = ConfigDict(frozen=True)

    landing_url: str = ""
    targets: dict[Metric, float] = Field(default_factory=dict)
