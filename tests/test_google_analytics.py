"""The client for Google Analytics, against a stand-in for Google. No real property was asked."""

from __future__ import annotations

import base64
import json
import logging
import sys
import zoneinfo
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from campaign_forge.domain.performance import Limit
from campaign_forge.exceptions import ConfigurationError, ResultSourceError
from campaign_forge.security.url_safety import UnresolvedHostError, UnsafeURLError
from campaign_forge.tools import google_account, google_analytics
from campaign_forge.tools.google_account import TOKEN_URL, read_key_file
from campaign_forge.tools.google_analytics import SCOPE, GoogleAnalytics, LinkVisits
from tests.fake_google import (
    DISABLED,
    EMAIL,
    NOW,
    PROPERTY,
    FakeGoogle,
    Pauses,
    account,
    refusal,
)

FIRST, LAST = date(2026, 12, 1), date(2026, 12, 20)
DAY = "2026-12-05"

HEADERS = {
    "dimensionHeaders": [
        {"name": "date"},
        {"name": "sessionManualCampaignName"},
        {"name": "sessionManualAdContent"},
    ],
    "metricHeaders": [{"name": "sessions"}, {"name": "keyEvents"}],
    "metadata": {},
}


def _row(day: str = "20261205", sessions: str = "1") -> dict[str, Any]:
    return {
        "dimensionValues": [{"value": day}, {"value": "a"}, {"value": "ads-1-v1"}],
        "metricValues": [{"value": sessions}, {"value": "0"}],
    }


def _client(google: FakeGoogle, pauses: Pauses | None = None, **parts: Any) -> GoogleAnalytics:
    return GoogleAnalytics(
        PROPERTY,
        account,
        transport=google.transport,
        clock=parts.pop("clock", lambda: NOW),
        sleep=(Pauses() if pauses is None else pauses).sleep,
    )


def _fails(google: FakeGoogle, pauses: Pauses | None = None) -> str:
    with pytest.raises(ResultSourceError) as caught:
        _client(google, pauses).visits(FIRST, LAST, ["summer-sale"])
    assert type(caught.value) is ResultSourceError
    return str(caught.value)


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #
def test_a_report_has_the_visits_of_the_asked_links() -> None:
    google = FakeGoogle(
        [
            (DAY, "Summer-Sale", "ads-1-v1", 12, 2.5),
            (DAY, "summer-sale", "", 3, 0),
            (DAY, "winter-sale", "ads-1-v1", 7, 1),
            (DAY, "winter-sale", "banner", 9, 1),
            ("2026-11-30", "summer-sale", "ads-1-v1", 99, 9),
        ]
    )
    client = _client(google)
    report = client.visits(FIRST, LAST, ["summer-sale"])
    # The names as Google has them, whatever they are written like.
    assert report.rows == (
        LinkVisits(date(2026, 12, 5), "Summer-Sale", "ads-1-v1", 12, 2.5),
        LinkVisits(date(2026, 12, 5), "summer-sale", "", 3, 0),
    )
    assert (report.time_zone, report.limits) == ("Etc/UTC", ())
    assert google.hosts == {
        "https://oauth2.googleapis.com",
        "https://analyticsdata.googleapis.com",
    }
    more = client.visits(FIRST, LAST, ["summer-sale"], content=r"[a-z]+-\d+-v\d+")
    assert [row.campaign for row in more.rows] == ["Summer-Sale", "summer-sale", "winter-sale"]


def test_the_sign_in_asks_for_reading_only_and_lasts_an_hour() -> None:
    google, now = FakeGoogle(), [NOW]
    client = _client(google, clock=lambda: now[0])
    client.visits(FIRST, LAST, ["a"])
    now[0] += 3000
    client.visits(FIRST, LAST, ["a"])
    assert google.claims == [
        {"iss": EMAIL, "scope": SCOPE, "aud": TOKEN_URL, "iat": int(NOW), "exp": int(NOW) + 3600}
    ]
    assert SCOPE.endswith(".readonly")
    now[0] += 600  # the token would end within the minute
    client.visits(FIRST, LAST, ["a"])
    assert len(google.claims) == 2


def test_a_token_that_ended_early_is_replaced_once() -> None:
    google = FakeGoogle([(DAY, "a", "ads-1-v1", 1, 0)])
    client = _client(google)
    client.visits(FIRST, LAST, ["a"])
    google.expire()
    assert len(client.visits(FIRST, LAST, ["a"]).rows) == 1
    google.instead.extend([refusal(401, "No.", "UNAUTHENTICATED")] * 2)
    with pytest.raises(ResultSourceError, match="does not accept the sign-in"):
        client.visits(FIRST, LAST, ["a"])


def test_a_long_report_comes_in_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(google_analytics, "PAGE_ROWS", 2)
    google = FakeGoogle([(f"2026-12-{day:02}", "a", "ads-1-v1", day, 0) for day in range(1, 6)])
    report = _client(google).visits(FIRST, LAST, ["a"])
    assert [row.visits for row in report.rows] == [1, 2, 3, 4, 5]
    assert [q["offset"] for q in google.questions] == ["0", "2", "4"]
    assert google.questions[0]["orderBys"][0] == {"dimension": {"dimensionName": "date"}}


def test_a_report_without_rows_is_an_answer() -> None:
    report = _client(FakeGoogle()).visits(FIRST, LAST, ["a"])
    assert (report.rows, report.time_zone) == ((), "Etc/UTC")


def test_what_limits_the_numbers_is_said() -> None:
    google = FakeGoogle([(DAY, "a", "ads-1-v1", 1, 0)])
    google.metadata |= {
        "subjectToThresholding": True,
        "dataLossFromOtherRow": True,
        "samplingMetadatas": [{"samplesReadCount": "250", "samplingSpaceSize": "1000"}],
        "dataTruncationReasons": [
            {"dataTruncationDate": "2026-12-03", "dataTruncationMessage": "Retention"},
            {"dataTruncationDate": "someday"},
        ],
    }
    assert _client(google).visits(FIRST, LAST, ["a"]).limits == (
        Limit(kind="sampled", share=0.25),
        Limit(kind="withheld"),
        Limit(kind="other_row"),
        Limit(kind="cut", day=date(2026, 12, 3)),
    )


@pytest.mark.parametrize("sample", [{}, {"samplesReadCount": "250"}, {"samplingSpaceSize": "0"}])
def test_a_sample_without_its_sizes_is_still_a_sample(sample: dict[str, str]) -> None:
    google = FakeGoogle([(DAY, "a", "ads-1-v1", 1, 0)])
    for samples in ([sample], [{"samplesReadCount": "1", "samplingSpaceSize": "2"}, sample]):
        google.metadata["samplingMetadatas"] = samples
        limits = _client(google).visits(FIRST, LAST, ["a"]).limits
        assert limits == (Limit(kind="sampled", share=None),)


@pytest.mark.parametrize(
    ("last", "unfinished"),
    [(27, None), (28, 28), (29, 28), (30, 28)],
)
def test_the_last_two_days_are_not_final(last: int, unfinished: int | None) -> None:
    limits = _client(FakeGoogle()).visits(FIRST, date(2026, 12, last), ["a"]).limits
    days = [Limit(kind="unfinished", day=date(2026, 12, unfinished))] if unfinished else []
    assert list(limits) == days


def test_the_time_zone_of_the_property_decides_which_days_those_are() -> None:
    google = FakeGoogle()
    # At 1:00 in UTC it is still the day before in New York.
    google.metadata["timeZone"] = "America/New_York"
    if not zoneinfo.available_timezones():
        pytest.skip("This computer knows no time zones.")
    client = _client(google, clock=lambda: NOW - 9 * 3600)
    assert client.visits(FIRST, date(2026, 12, 27), ["a"]).limits == (
        Limit(kind="unfinished", day=date(2026, 12, 27)),
    )


@pytest.mark.parametrize("zone", ["Nowhere/Land", ""])
def test_no_day_is_called_final_too_early_if_the_time_zone_is_unknown(zone: str) -> None:
    """Where a day ends last, it is still 22:00 of the day before."""
    google = FakeGoogle()
    google.metadata["timeZone"] = zone
    client = _client(google)
    assert client.visits(FIRST, date(2026, 12, 26), ["a"]).limits == ()
    assert client.visits(FIRST, date(2026, 12, 27), ["a"]).limits == (
        Limit(kind="unfinished", day=date(2026, 12, 27)),
    )


def test_a_row_for_rare_days_is_left_out_and_said() -> None:
    google = FakeGoogle()
    google.instead.append((200, {**HEADERS, "rowCount": 2, "rows": [_row("(other)"), _row()]}))
    report = _client(google).visits(FIRST, LAST, ["a"])
    assert [row.day for row in report.rows] == [date(2026, 12, 5)]
    assert report.limits == (Limit(kind="other_row"),)


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #
def test_the_reasons_for_no_report_are_told_apart() -> None:
    google, pauses = FakeGoogle(), Pauses()
    google.instead.append(
        refusal(403, "User does not have sufficient permissions.", "PERMISSION_DENIED")
    )
    assert "give its email address the role Viewer" in _fails(google, pauses)
    google.instead.append((403, DISABLED))
    message = _fails(google, pauses)
    assert "Data API is not enabled" in message
    assert "4711" not in message
    google.instead.append(
        refusal(429, "Exhausted property tokens per hour.\nCome back.", "RESOURCE_EXHAUSTED")
    )
    assert _fails(google, pauses) == (
        "The free quota of this Google Analytics property is used up for now. "
        "Google says: Exhausted property tokens per hour. Come back."
    )
    google.instead.append(refusal(400, "x" * 5000, "INVALID_ARGUMENT"))
    assert len(_fails(google, pauses)) < 400
    # None of them gets better by asking again.
    assert pauses == []


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        ({"error": "invalid_grant", "error_description": "Invalid JWT Signature."}, "Make a new"),
        ({"error": "invalid_client"}, "Make a new"),
        (
            {
                "error": "invalid_grant",
                "error_description": "Invalid JWT: Token must be a short-lived token (60 "
                "minutes) and in a reasonable timeframe.",
            },
            "clock of the server is wrong",
        ),
        ({"error": "unauthorized_client"}, "refused the sign-in"),
        ([], "refused the sign-in"),
    ],
)
def test_a_key_that_google_refuses(answer: Any, words: str) -> None:
    google = FakeGoogle()
    google.tokens_instead.append((400, answer))
    assert words in _fails(google)


@pytest.mark.parametrize(
    ("failure", "words"),
    [
        ((500, {}), "a problem of its own (HTTP 500)"),
        ((503, b"<html>"), "a problem of its own (HTTP 503)"),
        (httpx.ReadTimeout("slow"), "did not answer within 20 seconds"),
        (httpx.ConnectError("https://secret.example/token"), "no connection to Google (ConnectE"),
        (UnresolvedHostError("no address"), "connected to the internet"),
    ],
)
def test_a_temporary_failure_is_tried_again(failure: Any, words: str) -> None:
    google, pauses = FakeGoogle([(DAY, "a", "ads-1-v1", 1, 0)]), Pauses()
    google.instead.extend([failure, failure])
    assert len(_client(google, pauses).visits(FIRST, LAST, ["a"]).rows) == 1
    assert pauses == [1, 3]
    google.instead.extend([failure] * 3)
    message = _fails(google)
    assert words in message
    assert "secret" not in message
    assert not google.instead


@pytest.mark.parametrize("what", ["instead", "tokens_instead"])
def test_an_answer_that_does_not_end_is_given_up(
    monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    """Every piece comes in time, so only a limit for the whole answer helps."""
    now = [0.0]
    monkeypatch.setattr(google_account, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def drop_by_drop() -> Iterator[bytes]:
        for _ in range(100):
            now[0] += 1
            yield b" "
        yield json.dumps({**HEADERS, "access_token": "t", "expires_in": 3599}).encode()

    google = FakeGoogle()
    getattr(google, what).extend([(200, drop_by_drop()) for _ in range(3)])
    assert "did not answer within 20 seconds" in _fails(google)
    assert now[0] < 100


def test_the_words_of_google_are_shown_without_an_address() -> None:
    google = FakeGoogle()
    google.instead.append(
        refusal(400, "Not from 203.0.113.7,\nnor from 2001:db8::17.", "INVALID_ARGUMENT")
    )
    with pytest.raises(ResultSourceError) as caught:
        _client(google).visits(FIRST, LAST, ["a"])
    assert caught.value.message == "Google Analytics refused the question (HTTP 400)."
    assert str(caught.value) == (
        "Google Analytics refused the question (HTTP 400). "
        "Google says: Not from [address], nor from [address]."
    )


def test_a_sign_in_that_fails_for_now_is_tried_again() -> None:
    google, pauses = FakeGoogle(), Pauses()
    google.tokens_instead.append((503, b""))
    _client(google, pauses).visits(FIRST, LAST, ["a"])
    assert pauses == [1]


def test_a_private_address_is_not_asked() -> None:
    google, pauses = FakeGoogle(), Pauses()
    google.instead.append(UnsafeURLError("10.0.0.1"))
    assert "leads into a private network" in _fails(google, pauses)
    assert pauses == []


@pytest.mark.parametrize(
    "body",
    [
        b"<html>Welcome to the hotel</html>",
        {},
        [],
        {"metadata": {}, "rowCount": 3},
        {**HEADERS, "rowCount": 1, "rows": [_row(day="yesterday")]},
        {**HEADERS, "rowCount": 1, "rows": [_row(sessions="many")]},
        {**HEADERS, "rowCount": 1, "rows": [_row(sessions="nan")]},
        {**HEADERS, "rowCount": 1, "rows": [_row(sessions="-1")]},
        {**HEADERS, "rowCount": 1, "rows": [{"dimensionValues": [], "metricValues": []}]},
        {**HEADERS, "metricHeaders": [{"name": "users"}], "rowCount": 1, "rows": [_row()]},
        # Is this all? And which of two rows about the same link is right?
        {**HEADERS, "rows": [_row()]},
        {**HEADERS, "rowCount": 1, "rows": [_row(), _row("20261206")]},
        {**HEADERS, "rowCount": 2, "rows": [_row(), _row()]},
    ],
)
def test_a_broken_answer_gives_no_numbers(body: Any) -> None:
    google = FakeGoogle()
    google.instead.append((200, body))
    assert "cannot be read" in _fails(google)


@pytest.mark.parametrize("one_goes", [False, True])
def test_pages_that_moved_meanwhile_give_no_numbers(
    monkeypatch: pytest.MonkeyPatch, one_goes: bool
) -> None:
    """A new row before the others moves the last one of a page to the next page as well."""
    monkeypatch.setattr(google_analytics, "PAGE_ROWS", 2)
    google = FakeGoogle([(f"2026-12-{day:02}", "a", "ads-1-v1", day, 0) for day in range(2, 7)])
    report = google._report

    def and_then_somebody_comes(question: dict[str, Any]) -> dict[str, Any]:
        page = report(question)
        if len(google.questions) == 1:
            google.visits.append(("2026-12-01", "a", "ads-1-v1", 1, 0))
            if one_goes:  # so that the number of rows says nothing
                google.visits.remove(("2026-12-06", "a", "ads-1-v1", 6, 0))
        return page

    monkeypatch.setattr(google, "_report", and_then_somebody_comes)
    with pytest.raises(ResultSourceError, match="cannot be read"):
        _client(google).visits(FIRST, LAST, ["a"])
    assert len(google.questions) == 2


def test_an_empty_name_and_no_name_are_two_rows() -> None:
    rows = [_row(), _row()]
    for row, name in zip(rows, ("", "(not set)"), strict=True):
        row["dimensionValues"][2]["value"] = name
    google = FakeGoogle()
    google.instead.append((200, {**HEADERS, "rowCount": 2, "rows": rows}))
    assert [row.content for row in _client(google).visits(FIRST, LAST, ["a"]).rows] == ["", ""]


def test_an_answer_cannot_fill_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    google = FakeGoogle([(DAY, "summer-sale", "ads-1-v1", 1, 0)])
    monkeypatch.setattr(google_analytics, "MAX_ROWS", 0)
    assert "Ask for a shorter period" in _fails(google)
    monkeypatch.setattr(google_analytics, "_MAX_ANSWER_BYTES", 100)
    assert "cannot be read" in _fails(google)


# --------------------------------------------------------------------------- #
# Settings and the key file
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("number", ["", "G-ABC123", "12 34", "0123", "123/../9", "\u0661\u0662"])
def test_a_property_is_a_number(number: str) -> None:
    with pytest.raises(ConfigurationError, match="must be the number of the property"):
        GoogleAnalytics.configured(number, "key.json")


def test_both_settings_are_needed() -> None:
    with pytest.raises(ConfigurationError, match="CF_GA4_KEY_FILE is missing"):
        GoogleAnalytics.configured(" properties/123 ", " ")


@pytest.mark.parametrize(
    ("content", "words"),
    [
        (None, "cannot be read"),
        (b"not json", "not the JSON key of a service account"),
        (b"[]", "not the JSON key of a service account"),
        (b'{"installed": {}}', "not the JSON key of a service account"),
        (b" " * 70_000 + b'{"type": "service_account"}', "not the JSON key"),
    ],
)
def test_a_wrong_key_file_is_named_without_its_path(
    tmp_path: Path, content: bytes | None, words: str
) -> None:
    path = tmp_path / "secret-place.json"
    if content is not None:
        path.write_bytes(content)
    client = GoogleAnalytics.configured(PROPERTY, str(path))
    with pytest.raises(ConfigurationError, match=words) as caught:
        client.check()
    assert "secret-place" not in str(caught.value)


def test_a_missing_package_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "key.json"
    path.write_text('{"type": "service_account"}', encoding="utf-8")
    monkeypatch.setitem(sys.modules, "google.auth", None)
    with pytest.raises(ConfigurationError, match="pip install google-auth"):
        read_key_file(path)


def _key_file(path: Path, **changes: Any) -> tuple[Path, Any]:
    """A key file as the console makes it, with a key that was made for this test."""
    pytest.importorskip("google.auth.crypt")
    serialization = pytest.importorskip("cryptography.hazmat.primitives.serialization")
    rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    info = {
        "type": "service_account",
        "private_key_id": "key-1",
        "private_key": pem.decode(),
        "client_email": EMAIL,
        # Not believed: the tokens come from Google and from nowhere else.
        "token_uri": "https://evil.example/token",
        **changes,
    }
    path.write_text(json.dumps(info), encoding="utf-8")
    return path, key


def test_the_claims_are_signed_with_the_key_of_the_file(tmp_path: Path) -> None:
    path, key = _key_file(tmp_path / "key.json")
    padding = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.padding")
    hashes = pytest.importorskip("cryptography.hazmat.primitives.hashes")
    found = read_key_file(path)
    assert found.email == EMAIL
    assert "example-project" not in repr(found)
    signed = found.sign({"iss": EMAIL, "scope": SCOPE, "aud": TOKEN_URL, "iat": 1, "exp": 2})
    head, claims, signature = signed.split(b".")

    def plain(part: bytes) -> bytes:
        return base64.urlsafe_b64decode(part + b"=" * (-len(part) % 4))

    assert json.loads(plain(head)) == {"alg": "RS256", "typ": "JWT", "kid": "key-1"}
    assert json.loads(plain(claims))["aud"] == TOKEN_URL
    # Raises if the signature is of another key or another text.
    key.public_key().verify(
        plain(signature), head + b"." + claims, padding.PKCS1v15(), hashes.SHA256()
    )


@pytest.mark.parametrize("changes", [{"private_key": "broken"}, {"client_email": ""}])
def test_a_damaged_key_is_named_without_its_text(tmp_path: Path, changes: dict[str, str]) -> None:
    path, _ = _key_file(tmp_path / "key.json", **changes)
    with pytest.raises(ConfigurationError, match="is damaged"):
        read_key_file(path)


def test_no_failure_writes_the_token_into_the_log(caplog: pytest.LogCaptureFixture) -> None:
    google = FakeGoogle()
    with caplog.at_level(logging.DEBUG):
        google.instead.extend([(500, {}), (400, {"error": {"message": "no"}})])
        _fails(google)
    assert "token-1" not in caplog.text
    assert EMAIL not in caplog.text
