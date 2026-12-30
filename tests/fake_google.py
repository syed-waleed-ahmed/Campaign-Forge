"""A stand-in for the two hosts of Google that the Analytics source asks.

It filters, sorts and pages the visits it was given as the documentation describes, so a wrong
question gives a wrong answer here too. Nothing leaves the computer.
"""

from __future__ import annotations

import json
import re
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs

import httpx

from campaign_forge.tools.google_account import ServiceAccount

#: 30 December 2026, 10:00 in UTC.
NOW = datetime(2026, 12, 30, 10, tzinfo=timezone.utc).timestamp()
PROPERTY = "123456789"
EMAIL = "reader@example-project.iam.gserviceaccount.com"
SECRET_KEY = "a-private-key-that-nobody-may-see"

#: day, utm_campaign, utm_content, sessions, key events
Visit = tuple[str, str, str, int, float]

DISABLED = {
    "error": {
        "code": 403,
        "message": "Google Analytics Data API has not been used in project 4711 before or it is "
        "disabled.",
        "status": "PERMISSION_DENIED",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "SERVICE_DISABLED",
                "domain": "googleapis.com",
            }
        ],
    }
}


def refusal(status: int, message: str, name: str) -> tuple[int, dict[str, Any]]:
    return status, {"error": {"code": status, "message": message, "status": name}}


def account() -> ServiceAccount:
    """An account whose signature is the claims themselves, so that they can be looked at."""
    return ServiceAccount(EMAIL, lambda claims: json.dumps(claims).encode().hex().encode())


class FakeGoogle:
    def __init__(self, visits: Sequence[Visit] = ()) -> None:
        self.visits = list(visits)
        self.metadata: dict[str, Any] = {"timeZone": "Etc/UTC", "currencyCode": "EUR"}
        #: What the next reports are answered with, instead of a report.
        self.instead: deque[tuple[int, Any] | Exception] = deque()
        #: The same for the sign-in.
        self.tokens_instead: deque[tuple[int, Any] | Exception] = deque()
        self.questions: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []
        self.hosts: set[str] = set()
        self._valid = ""

    def transport(self) -> httpx.BaseTransport:
        return httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.hosts.add(f"{request.url.scheme}://{request.url.host}")
        if request.url.host == "oauth2.googleapis.com":
            return self._token(request)
        assert request.url.host == "analyticsdata.googleapis.com"
        assert request.method == "POST"
        assert request.url.path == f"/v1beta/properties/{PROPERTY}:runReport"
        if self.instead:
            return _planned(self.instead.popleft(), request)
        if request.headers["authorization"] != f"Bearer {self._valid}" or not self._valid:
            status, body = refusal(401, "Request had invalid credentials.", "UNAUTHENTICATED")
            return httpx.Response(status, json=body)
        question = json.loads(request.content)
        self.questions.append(question)
        return httpx.Response(200, json=self._report(question))

    def _token(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/token"
        if self.tokens_instead:
            return _planned(self.tokens_instead.popleft(), request)
        form = parse_qs(request.content.decode())
        assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
        self.claims.append(json.loads(bytes.fromhex(form["assertion"][0])))
        self._valid = f"token-{len(self.claims)}"
        return httpx.Response(
            200, json={"access_token": self._valid, "expires_in": 3599, "token_type": "Bearer"}
        )

    def expire(self) -> None:
        """End the token before its time."""
        self._valid = ""

    def _report(self, question: dict[str, Any]) -> dict[str, Any]:
        assert [d["name"] for d in question["dimensions"]] == [
            "date",
            "sessionManualCampaignName",
            "sessionManualAdContent",
        ]
        assert [m["name"] for m in question["metrics"]] == ["sessions", "keyEvents"]
        (period,) = question["dateRanges"]
        rows = sorted(
            visit
            for visit in self.visits
            if period["startDate"] <= visit[0] <= period["endDate"]
            and _fits(question["dimensionFilter"], visit)
        )
        start = int(question["offset"])
        report: dict[str, Any] = {
            "dimensionHeaders": question["dimensions"],
            "metricHeaders": [{**m, "type": "TYPE_INTEGER"} for m in question["metrics"]],
            "metadata": self.metadata,
            "kind": "analyticsData#runReport",
        }
        # Google leaves out what is empty.
        if page := rows[start : start + int(question["limit"])]:
            report["rows"] = [
                {
                    "dimensionValues": [
                        {"value": day.replace("-", "")},
                        {"value": campaign or "(not set)"},
                        {"value": content or "(not set)"},
                    ],
                    "metricValues": [{"value": str(sessions)}, {"value": str(events)}],
                }
                for day, campaign, content, sessions, events in page
            ]
        if rows:
            report["rowCount"] = len(rows)
        return report


def _fits(expression: dict[str, Any], visit: Visit) -> bool:
    if "orGroup" in expression:
        return any(_fits(part, visit) for part in expression["orGroup"]["expressions"])
    wanted = expression["filter"]
    values = {"sessionManualCampaignName": visit[1], "sessionManualAdContent": visit[2]}
    value, text = values[wanted["fieldName"]], wanted["stringFilter"]
    assert text["caseSensitive"] is False
    if text["matchType"] == "EXACT":
        return value.casefold() == str(text["value"]).casefold()
    assert text["matchType"] == "FULL_REGEXP"
    return re.fullmatch(text["value"], value, re.IGNORECASE) is not None


def _planned(planned: tuple[int, Any] | Exception, request: httpx.Request) -> httpx.Response:
    if isinstance(planned, httpx.RequestError):
        planned.request = request
    if isinstance(planned, Exception):
        raise planned
    status, body = planned
    if isinstance(body, (bytes, Iterator)):  # the pieces of one come one by one
        return httpx.Response(status, content=body)
    return httpx.Response(status, json=body)


#: Waits for nothing, and remembers how long it should have.
class Pauses(list[float]):
    @property
    def sleep(self) -> Callable[[float], None]:
        return self.append
