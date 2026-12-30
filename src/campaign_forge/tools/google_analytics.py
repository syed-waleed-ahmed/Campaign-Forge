"""Asks a Google Analytics 4 property how many visits tagged links brought (ADR-074).

https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport
Only two hosts are ever asked, and only for reading. Asking again changes nothing, so a
temporary failure is tried again by itself.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..domain.performance import Limit
from ..exceptions import ConfigurationError, ResultSourceError
from ..security.url_safety import UnresolvedHostError, UnsafeURLError
from .google_account import (
    BodyTooLargeError,
    ReadAccount,
    TemporaryGoogleError,
    TokenSource,
    read_body,
    read_key_file,
)
from .outgoing import shown_words
from .pinned import PinnedTransport

SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
REPORT_URL = "https://analyticsdata.googleapis.com/v1beta/properties/{property}:runReport"
#: Google calls utm_campaign and utm_content by these names. They are of the visit, so a key
#: event counts for the link that started the visit.
_DAY, _CAMPAIGN, _CONTENT = "date", "sessionManualCampaignName", "sessionManualAdContent"
_DIMENSIONS = (_DAY, _CAMPAIGN, _CONTENT)
_METRICS = ("sessions", "keyEvents")
#: Google writes this for a visit without the tag, and the other for rare values together.
_NOT_SET, _OTHER = "(not set)", "(other)"
PAGE_ROWS = 10_000
#: The links of one campaign on every day of two years have fewer.
MAX_ROWS = 100_000
#: No website has more visits on a day, and the database could not store it.
MAX_COUNT = 1e12
_MAX_ANSWER_BYTES = 16 * 1024 * 1024
_TIMEOUT_S = 20.0
#: The pause before each further attempt.
_RETRY_AFTER_S = (1.0, 3.0)
#: Google: "Data processing can take 24-48 hours. During that time, data in your reports may
#: change." https://support.google.com/analytics/answer/11198161
_STILL_COUNTING = timedelta(hours=48)
#: Where a day ends last.
_LAST_ZONE = timezone(timedelta(hours=-12))

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LinkVisits:
    """The visits that links with one campaign and one content brought on one day."""

    day: date
    #: Empty for a link without the tag.
    campaign: str
    content: str
    visits: int
    key_events: float


@dataclass(frozen=True)
class VisitReport:
    rows: tuple[LinkVisits, ...]
    #: The one of the property, which decides when a day begins.
    time_zone: str
    limits: tuple[Limit, ...]


class GoogleAnalytics:
    """One property, read with one service account."""

    def __init__(
        self,
        property_id: str,
        read_account: ReadAccount,
        *,
        transport: Callable[[], httpx.BaseTransport] = PinnedTransport,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._property = property_id
        self._read_account = read_account
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._tokens = TokenSource(read_account, SCOPE, clock=clock)

    @classmethod
    def configured(cls, property_id: str, key_file: str, **parts: Any) -> GoogleAnalytics:
        """
        Raises:
            ConfigurationError: if a value cannot be used. The message contains none of them.
        """
        number = property_id.strip().removeprefix("properties/")
        if not re.fullmatch(r"[1-9][0-9]{0,18}", number, re.ASCII):
            raise ConfigurationError(
                "CF_GA4_PROPERTY_ID must be the number of the property, such as 123456789. "
                "An id that starts with G- belongs to a data stream."
            )
        if not key_file.strip():
            raise ConfigurationError(
                "CF_GA4_KEY_FILE is missing: the path of the service account's JSON key."
            )
        return cls(number, partial(read_key_file, Path(key_file.strip())), **parts)

    def check(self) -> None:
        """Look at the settings again without asking Google.

        Raises:
            ConfigurationError: if the key file cannot be used now.
        """
        self._read_account()

    def visits(
        self, first: date, last: date, campaigns: Sequence[str], *, content: str | None = None
    ) -> VisitReport:
        """The visits of all links with one of the ``campaigns``.

        Args:
            content: a pattern (RE2). Links of other campaigns whose content fits it are in the
                report too.

        Raises:
            ConfigurationError: if the key file cannot be used.
            ResultSourceError: with why there is no report.
        """
        question = _question(first, last, campaigns, content)
        rows: list[LinkVisits] = []
        links: set[tuple[str, ...]] = set()
        limits: dict[str, Limit] = {}
        zone, seen = "", 0
        count: int | None = None
        with httpx.Client(transport=self._transport(), timeout=_TIMEOUT_S) as client:
            while True:
                page = self._page(client, {**question, "offset": str(seen)})
                if page.rowCount > MAX_ROWS:
                    raise ResultSourceError(
                        f"Google Analytics has more than {MAX_ROWS:,} rows for these days. "
                        "Ask for a shorter period."
                    )
                found, lost = _rows(page)
                rows += found
                seen += len(page.rows)
                links.update(tuple(v.value for v in row.dimensionValues) for row in page.rows)
                # A visit that comes in between two pages moves the rows after it. Then one of
                # them is there twice, or another one never.
                moved = count not in (None, page.rowCount) or len(links) < seen
                if moved or seen > page.rowCount:
                    raise ResultSourceError(_UNREADABLE)
                count = page.rowCount
                zone = page.metadata.timeZone or zone
                limits |= {limit.kind: limit for limit in _limits(page.metadata, lost)}
                if seen >= page.rowCount:
                    break
                if not page.rows:
                    raise ResultSourceError(_UNREADABLE)
        if fresh := _unfinished(first, last, self._clock(), zone):
            limits[fresh.kind] = fresh
        return VisitReport(tuple(rows), zone, tuple(limits.values()))

    def _page(self, client: httpx.Client, question: dict[str, Any]) -> _Report:
        """One page of the report. A temporary failure is tried again a few times."""
        for pause in (*_RETRY_AFTER_S, None):
            try:
                return self._ask(client, question)
            except TemporaryGoogleError as exc:
                if pause is None:
                    raise ResultSourceError(str(exc)) from None
                logger.info("Google Analytics is asked again: %s", exc)
            self._sleep(pause)
        raise AssertionError("the last attempt returns or raises")

    def _ask(self, client: httpx.Client, question: dict[str, Any]) -> _Report:
        try:
            status, body = self._post(client, question)
            if status == 401:  # with a token that ended early: a new one may do
                status, body = self._post(client, question)
        except httpx.TimeoutException:
            raise TemporaryGoogleError(
                f"Google did not answer within {_TIMEOUT_S:.0f} seconds. Try again later."
            ) from None
        except UnresolvedHostError:
            raise TemporaryGoogleError(
                "Google was not found. Is this server connected to the internet?"
            ) from None
        except UnsafeURLError:
            raise ResultSourceError(
                "On this server, the address of Google leads into a private network, so it was "
                "not asked."
            ) from None
        except httpx.HTTPError as exc:
            # Not the text of the error: it may have more in it than its kind.
            raise TemporaryGoogleError(
                f"There was no connection to Google ({type(exc).__name__}). Try again later."
            ) from None
        except BodyTooLargeError:
            raise ResultSourceError(_UNREADABLE) from None
        if status >= 500:
            raise TemporaryGoogleError(
                f"Google Analytics has a problem of its own (HTTP {status}). Try again later."
            )
        if status != 200:
            raise _refused(status, body)
        try:
            return _Report.model_validate_json(body)
        except ValidationError:
            raise ResultSourceError(_UNREADABLE) from None

    def _post(self, client: httpx.Client, question: dict[str, Any]) -> tuple[int, bytes]:
        token = self._tokens.token(client)
        with client.stream(
            "POST",
            REPORT_URL.format(property=self._property),
            json=question,
            headers={"Authorization": f"Bearer {token}"},
        ) as response:
            if response.status_code == 401:
                self._tokens.drop(token)
            return response.status_code, read_body(response, _MAX_ANSWER_BYTES)


def _question(
    first: date, last: date, campaigns: Sequence[str], content: str | None
) -> dict[str, Any]:
    wanted = [_filter(_CAMPAIGN, "EXACT", name) for name in campaigns]
    if content is not None:
        wanted.append(_filter(_CONTENT, "FULL_REGEXP", content))
    return {
        "dimensions": [{"name": name} for name in _DIMENSIONS],
        "metrics": [{"name": name} for name in _METRICS],
        "dateRanges": [{"startDate": first.isoformat(), "endDate": last.isoformat()}],
        "dimensionFilter": {"orGroup": {"expressions": wanted}},
        # Without an order of its own, a row could be on two pages, and another on none.
        "orderBys": [{"dimension": {"dimensionName": name}} for name in _DIMENSIONS],
        "limit": str(PAGE_ROWS),
    }


def _filter(field: str, match: str, value: str) -> dict[str, Any]:
    text = {"matchType": match, "value": value, "caseSensitive": False}
    return {"filter": {"fieldName": field, "stringFilter": text}}


# --------------------------------------------------------------------------- #
# The answer. Google leaves out what is empty.
# --------------------------------------------------------------------------- #
class _Named(BaseModel):
    name: str = ""


class _Value(BaseModel):
    value: str = ""


class _Row(BaseModel):
    dimensionValues: list[_Value]
    metricValues: list[_Value]


class _Sample(BaseModel):
    samplesReadCount: int = Field(default=0, ge=0)
    samplingSpaceSize: int = Field(default=0, ge=0)


class _Cut(BaseModel):
    dataTruncationDate: str = ""


class _Metadata(BaseModel):
    dataLossFromOtherRow: bool = False
    subjectToThresholding: bool = False
    samplingMetadatas: list[_Sample] = []
    dataTruncationReasons: list[_Cut] = []
    timeZone: str = Field(default="", max_length=100)


class _Report(BaseModel):
    dimensionHeaders: list[_Named] = []
    metricHeaders: list[_Named] = []
    rows: list[_Row] = []
    rowCount: int = Field(default=0, ge=0)
    metadata: _Metadata


_UNREADABLE = (
    "Google Analytics answered with something that cannot be read, so nothing was taken from it. "
    "Try again later."
)


def _rows(page: _Report) -> tuple[list[LinkVisits], bool]:
    """The rows of a page, and whether some of them say no day."""
    if not page.rows:
        return [], False
    names = [header.name for header in (*page.dimensionHeaders, *page.metricHeaders)]
    if names != [*_DIMENSIONS, *_METRICS]:
        raise ResultSourceError(_UNREADABLE)
    rows, lost = [], False
    for row in page.rows:
        if len(row.dimensionValues) != len(_DIMENSIONS) or len(row.metricValues) != len(_METRICS):
            raise ResultSourceError(_UNREADABLE)
        day, campaign, content = (cell.value for cell in row.dimensionValues)
        if day == _OTHER:
            lost = True
            continue
        try:
            rows.append(
                LinkVisits(
                    datetime.strptime(day, "%Y%m%d").date(),
                    "" if campaign == _NOT_SET else campaign,
                    "" if content == _NOT_SET else content,
                    round(_number(row.metricValues[0].value)),
                    _number(row.metricValues[1].value),
                )
            )
        except ValueError:
            raise ResultSourceError(_UNREADABLE) from None
    return rows, lost


def _number(text: str) -> float:
    value = float(text)
    if not 0 <= value <= MAX_COUNT:  # also not a number
        raise ValueError("no count")
    return value


def _limits(metadata: _Metadata, lost: bool) -> list[Limit]:
    limits = []
    if samples := metadata.samplingMetadatas:  # only a report from a sample has it
        share = None
        if all(sample.samplingSpaceSize for sample in samples):
            read = sum(sample.samplesReadCount for sample in samples)
            share = round(min(read / sum(sample.samplingSpaceSize for sample in samples), 1), 4)
        limits.append(Limit(kind="sampled", share=share))
    if metadata.subjectToThresholding:
        limits.append(Limit(kind="withheld"))
    if metadata.dataLossFromOtherRow or lost:
        limits.append(Limit(kind="other_row"))
    if metadata.dataTruncationReasons:
        days = [_day(cut.dataTruncationDate) for cut in metadata.dataTruncationReasons]
        limits.append(Limit(kind="cut", day=max((d for d in days if d), default=None)))
    return limits


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _unfinished(first: date, last: date, now: float, zone: str) -> Limit | None:
    """From which day on the numbers can still grow. Rather one day too many than too few."""
    try:
        place: tzinfo = ZoneInfo(zone)
    except (ValueError, OSError, ZoneInfoNotFoundError):  # not every computer knows the zones
        place = _LAST_ZONE
    since = (datetime.fromtimestamp(now, place) - _STILL_COUNTING).date()
    return Limit(kind="unfinished", day=max(first, since)) if last >= since else None


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #
class _Detail(BaseModel):
    reason: str = ""


class _Error(BaseModel):
    message: str = ""
    details: list[_Detail] = []


class _Refusal(BaseModel):
    error: _Error = _Error()


def _refused(status: int, body: bytes) -> ResultSourceError:
    try:
        error = _Refusal.model_validate_json(body).error
    except ValidationError:
        error = _Error()
    if status == 403 and any(d.reason == "SERVICE_DISABLED" for d in error.details):
        return ResultSourceError(
            "The Google Analytics Data API is not enabled in the Google Cloud project of the "
            "service account. Enable it there, wait a few minutes, and try again."
        )
    if status == 403:
        return ResultSourceError(
            "The service account may not read this property. In Google Analytics, give its email "
            "address the role Viewer, and check the number in CF_GA4_PROPERTY_ID."
        )
    if status == 401:
        return ResultSourceError(
            "Google Analytics does not accept the sign-in of the service account."
        )
    words = shown_words(error.message)
    said = f"Google says: {words}" if words else ""
    if status == 429:
        return ResultSourceError(
            "The free quota of this Google Analytics property is used up for now.", said=said
        )
    return ResultSourceError(f"Google Analytics refused the question (HTTP {status}).", said=said)
