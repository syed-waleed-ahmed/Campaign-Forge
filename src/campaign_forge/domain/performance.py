"""What a campaign achieved, as far as the user has imported it (ADR-056, ADR-074, ADR-075).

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
#: What web analytics counts on the website. It stands beside what a channel reports about
#: itself, and the two are never added up: they count the same people.
SiteMeasure = Literal["visits", "key_events"]
SITE_MEASURES: tuple[SiteMeasure, ...] = get_args(SiteMeasure)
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
    "visits",
    "key_events",
    "key_events_per_visit",
]
METRICS: tuple[Metric, ...] = get_args(Metric)
#: Targets that are met by staying at or below them.
COSTS: frozenset[Metric] = frozenset({"spend", "cpc", "cpa"})

#: Where the rows of an import are from: a file of the user, or a service that was asked.
Source = Literal["file", "ga4", "buffer", "brevo"]
#: Services that count the visits of a website, day by day (ADR-074).
VISIT_SOURCES: tuple[Source, ...] = ("ga4",)
#: Services that give each post or email its total since it went out (ADR-075).
TOTAL_SOURCES: tuple[Source, ...] = ("buffer", "brevo")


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
class ServiceRow(PerformanceRow):
    """The total of one post or email, on the day it went out."""

    source: Source
    #: The name of the service.
    service: str


@dataclass(frozen=True, kw_only=True)
class SiteRow:
    """What the link of one text brought to the website on one day."""

    day: date
    #: The channel of the text, as in the campaign.
    channel: str
    tag: str
    visits: int
    #: Web analytics can give a part of one to each of several visits.
    key_events: float


@dataclass(frozen=True, kw_only=True)
class SiteSum:
    """The website rows of one channel, day or text together. Each row has both numbers."""

    name: str
    rows: int
    visits: int
    key_events: float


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


@dataclass(frozen=True, kw_only=True)
class FileSum(Summed):
    """The rows of files with one channel and one text together. ``name`` is the channel."""

    tag: str


class Limit(BaseModel):
    """What limits the trust in the numbers of a service, as that service says it.

    * ``sampled``: they are an estimate from ``share`` of the data.
    * ``withheld``: small numbers are left out to protect the visitors.
    * ``other_row``: rare values are together in one row, so some of them are missing here.
    * ``cut``: nothing from before ``day`` is in them.
    * ``unfinished``: from ``day`` on the service was still counting.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["sampled", "withheld", "other_row", "cut", "unfinished"]
    share: float | None = None
    day: date | None = None


class PerformanceImport(BaseModel):
    """One imported file, or one answer of a service. Its rows cannot be changed; the import
    can only be deleted."""

    model_config = ConfigDict(frozen=True)

    id: str
    campaign_id: str
    #: Counts up in a campaign. Where a newer import replaces an older one, the higher counts.
    number: int = Field(ge=1)
    source: Source
    name: str
    rows: int
    #: How many of the rows no newer import replaces.
    counted: int
    #: Rows of the file that could not be read and are not in the numbers.
    skipped: int
    #: The days of the rows. For visits: the days that were asked for, also those without one.
    first_day: date
    last_day: date
    limits: tuple[Limit, ...]
    #: The names of the campaign in links that a service was asked for.
    link_names: tuple[str, ...]
    created_at: datetime


class Measurement(BaseModel):
    """What the user wants to reach, and where the links of the campaign lead."""

    model_config = ConfigDict(frozen=True)

    landing_url: str = ""
    targets: dict[Metric, float] = Field(default_factory=dict)
