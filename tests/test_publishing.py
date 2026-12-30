"""Links, the calendar and the files for other tools. Every file is read again and compared
with the texts that it was made from."""

from __future__ import annotations

import contextlib
import csv
import io
import itertools
import json
import zipfile
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest
from pydantic import TypeAdapter, ValidationError

from campaign_forge.agents.schemas import CORE_COPY_KIND
from campaign_forge.domain.artifacts import ProducedBy
from campaign_forge.domain.campaign import CampaignDates
from campaign_forge.domain.origin import BY_A_MODEL, BY_BOTH, source_type, written_by
from campaign_forge.exceptions import ConflictError, InvalidAddressError, NotFoundError
from campaign_forge.orchestration.definition import Identifier
from campaign_forge.services import Platform
from campaign_forge.services.files import CalendarEvent, csv_file, harmless, ics_file, zip_file
from campaign_forge.services.links import landing_address, tagged_link
from campaign_forge.services.parts import Part, Tag, parts_of, read_tag
from campaign_forge.storage import campaigns as campaign_storage
from campaign_forge.storage import performance as performance_storage
from campaign_forge.storage import reviews as review_storage
from tests import campaign_data
from tests.campaign_data import ME, OTHER
from tests.test_campaigns import BRIEF, _generate, _new, _platform

LANDING = "https://example.com/bottle?size=1l#order"
FILES = ("ads.csv", "social-calendar.csv", "calendar.ics", "emails.zip")


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = campaign_data.platform(tmp_path)
    yield built
    built.close()


def _start(platform: Platform, campaign: str, day: date) -> None:
    revision = platform.campaigns.view(ME, campaign).campaign.revision
    platform.campaigns.update(ME, campaign, revision=revision, dates=CampaignDates(start=day))


def _table(content: bytes) -> list[dict[str, str]]:
    """A CSV file as a program reads it, without the marks against formulas."""
    rows = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""))
    return [{name: _plain(cell) for name, cell in row.items()} for row in rows]


def _plain(cell: str) -> str:
    return cell[1:] if cell.startswith("'") and harmless(cell[1:]) == cell else cell


def _events(content: bytes) -> list[dict[str, str]]:
    """The entries of an iCalendar file, read as RFC 5545 says."""
    text = content.decode("utf-8")
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    events: list[dict[str, str]] = []
    for line in text.replace("\r\n ", "").removesuffix("\r\n").split("\r\n"):
        name, value = line.split(":", 1)
        if line == "BEGIN:VEVENT":
            events.append({})
        elif events:
            assert name not in events[-1]
            events[-1][name] = value if name == "URL" else _unescaped(value)
        if line == "END:VEVENT":
            del events[-1]["END"]
    return events


def _unescaped(value: str) -> str:
    out, letters = "", iter(value)
    for letter in letters:
        if letter == "\\":
            escaped = next(letters)
            out += "\n" if escaped == "n" else escaped
        else:
            assert letter not in ",;"
            out += letter
    return out


# --------------------------------------------------------------------------- #
# Tags and links
# --------------------------------------------------------------------------- #
def test_a_tag_names_a_text_its_part_and_its_version() -> None:
    tag = Tag("ads", 2, 13)
    assert str(tag) == "ads-2-v13"
    assert read_tag(" ADS-2-v13 ") == tag
    for text in (
        "",
        "ads",
        "ads-2",
        "ads-0-v1",
        "ads-1-v0",
        "ads-1-v1x",
        "a b-1-v1",
        "ads-\u0661-v1",
    ):
        assert read_tag(text) is None


def test_every_text_of_a_workflow_has_a_tag_that_can_be_read() -> None:
    longest = "a" * 60
    outputs = TypeAdapter(Identifier)
    assert outputs.validate_python(longest) == longest
    with pytest.raises(ValidationError):
        outputs.validate_python(longest + "a")
    assert read_tag(str(Tag(longest, 1, 1))) == Tag(longest, 1, 1)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://localhost:3000/a%20b",
        "https://m\u00fcnchen.example/stra\u00dfe?a=1&b=2#top",
    ],
)
def test_an_address_is_kept_as_it_was_typed(url: str) -> None:
    assert landing_address(f" {url}\n") == url


@pytest.mark.parametrize(
    ("url", "problem"),
    [
        ("example.com", "begin with https"),
        ("javascript:alert(1)", "begin with https"),
        ("file:///etc/passwd", "begin with https"),
        ("https://", "begin with https"),
        ("https://me:secret@example.com", "password"),
        ("https://me@example.com", "password"),
        ("https://example.com/a b", "space"),
        ("https://example.com/\x00", "space"),
        ('https://example.com/"><script>', "not allowed"),
        ("https://example.com:99999", "not an address"),
        ("https://[::1", "not an address"),
        ("https://example.com/" + "a" * 2000, "more than 2000"),
    ],
)
def test_what_people_cannot_open_is_no_address(url: str, problem: str) -> None:
    with pytest.raises(InvalidAddressError, match=problem) as refused:
        landing_address(url)
    assert "secret" not in str(refused.value)


def test_a_link_names_the_place_the_way_the_campaign_and_the_text() -> None:
    part = Part("ad", 2, "variants.1", "Google Search", "Cold")
    link = tagged_link(LANDING, "Summer & sun: 50%", Tag("ads", 2, 3), part)
    split = urlsplit(link)
    assert link.startswith("https://example.com/bottle?size=1l&utm_") and split.fragment == "order"
    assert parse_qs(split.query, strict_parsing=True) == {
        "size": ["1l"],
        "utm_source": ["google-search"],
        "utm_medium": ["paid"],
        "utm_campaign": ["summer-sun-50"],
        "utm_content": ["ads-2-v3"],
    }


def test_a_link_replaces_older_tags_and_keeps_the_rest_as_written() -> None:
    landing = "https://example.com/?a=%2B+x&utm_source=old&b&utm%5Fmedium=old&utm_term=keep&a=2"
    link = tagged_link(landing, "S", Tag("email", 1, 1), Part("email", 1, "", "Email", ""))
    query = urlsplit(link).query
    assert query.startswith("a=%2B+x&b&utm_term=keep&a=2&utm_source=email&utm_medium=email&")
    names = [name for name, _ in parse_qsl(query)]
    assert len([n for n in names if n == "utm_source"]) == 1 and "old" not in query


def test_a_link_works_for_names_in_any_alphabet() -> None:
    part = Part("post", 1, "", "\u0641\u06cc\u0633 \u0628\u06a9", "")
    link = tagged_link(
        "https://example.com", "\u0633\u06cc\u0644 &\n2027", Tag("social", 1, 1), part
    )
    assert link.isascii() and "\n" not in link
    query = parse_qs(urlsplit(link).query)
    assert query["utm_source"] == ["\u0641\u06cc\u0633-\u0628\u06a9"]
    assert query["utm_campaign"] == ["\u0633\u06cc\u0644-2027"]
    nameless = tagged_link(
        "https://example.com", "!!!", Tag("social", 1, 1), Part("post", 1, "", "?", "")
    )
    assert "utm_source=other" in nameless and "utm_campaign=campaign&" in nameless


def test_every_ad_post_and_email_gets_a_link_once_there_is_a_landing_page(
    platform: Platform,
) -> None:
    campaign = campaign_data.campaign(platform)
    before = platform.publishing.view(ME, campaign)
    assert {entry.link for entry in before.entries} == {""}
    platform.results.set_landing_url(ME, campaign, LANDING)
    entries = platform.publishing.view(ME, campaign).entries
    assert [str(entry.tag) for entry in entries] == [
        *("ads-1-v1", "ads-2-v1"),
        *("social-1-v1", "social-2-v1", "social-3-v1"),
        *("email-1-v1", "email-2-v1", "email-3-v1"),
    ]
    tags = [parse_qs(urlsplit(entry.link).query)["utm_content"][0] for entry in entries]
    assert tags == [str(entry.tag) for entry in entries]


def test_the_core_copy_has_no_parts_of_its_own() -> None:
    assert parts_of(campaign_data.text(CORE_COPY_KIND, campaign_data.COPY)) == []


# --------------------------------------------------------------------------- #
# The calendar
# --------------------------------------------------------------------------- #
def test_the_calendar_counts_days_until_there_is_a_start_date(platform: Platform) -> None:
    campaign = campaign_data.campaign(platform)
    view = platform.publishing.view(ME, campaign)
    assert view.start is None
    # An email that is sent on day 0 goes out on the first day.
    assert [(e.part.day, e.part.kind, e.part.label, e.date) for e in view.calendar()] == [
        (1, "post", "First day", None),
        (1, "email", "Letter 1", None),
        (4, "post", "Fourth day", None),
        (4, "email", "Letter 2", None),
        (11, "post", "Last day", None),
        (41, "email", "Letter 3", None),
    ]


def test_the_order_does_not_depend_on_which_text_was_ready_first(platform: Platform) -> None:
    def order(campaign: str) -> tuple[list[str], list[str]]:
        texts = platform.campaigns.view(ME, campaign).content
        calendar = platform.publishing.view(ME, campaign).calendar()
        return [text.item.name for text in texts], [entry.part.label for entry in calendar]

    at_once = campaign_data.campaign(platform)
    # Posts and emails are written at the same time, and the page looks while they are.
    emails_first = campaign_data.campaign(platform, ready=["email", "ads"])
    assert order(emails_first) == order(at_once)
    assert order(at_once)[0] == ["copy", "ads", "social", "email"]


@pytest.mark.parametrize(
    ("start", "days"),
    [
        (date(2026, 12, 29), ["2026-12-29", "2027-01-01", "2027-01-08", "2027-02-07"]),
        (date(2028, 2, 26), ["2028-02-26", "2028-02-29", "2028-03-07", "2028-04-06"]),
        # The clocks change on 28 March 2027 in Europe. A day is a day.
        (date(2027, 3, 27), ["2027-03-27", "2027-03-30", "2027-04-06", "2027-05-06"]),
    ],
)
def test_real_days_are_counted_from_the_start(
    platform: Platform, start: date, days: list[str]
) -> None:
    campaign = campaign_data.campaign(platform)
    _start(platform, campaign, start)
    view = platform.publishing.view(ME, campaign)
    dates = [entry.date for entry in view.calendar()]
    assert sorted({day.isoformat() for day in dates if day}) == days
    assert all(entry.date is None for entry in view.entries if entry.part.kind == "ad")


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "cell",
    [
        '=HYPERLINK("http://evil.example";"x")',
        "+1 555",
        "-- the best bottle",
        "@ecosip says hi",
        "\t=1+1",
        "\n=1+1",
        "  =1+1",
        "\uff1d1+1",
        "'=1+1",
        "''@x",
    ],
)
def test_a_cell_that_would_run_is_marked_and_comes_back(cell: str) -> None:
    written = harmless(cell)
    assert written == f"'{cell}" and _plain(written) == cell
    (row,) = _table(csv_file(["A"], [[cell]]))
    assert row["A"] == cell


@pytest.mark.parametrize("cell", ["", "Cold", "'tis the season", "50% off = good", "a\nb", "3"])
def test_other_cells_stay_as_they_are(cell: str) -> None:
    assert harmless(cell) == cell == _plain(cell)


def test_the_ads_file_has_every_ad_as_it_is(platform: Platform) -> None:
    ads = json.loads(json.dumps(campaign_data.ADS))
    ads["variants"][0]["headline"] = "=2+5+cmd|' /C calc'!A0"
    ads["variants"][1]["primary_text"] = 'Two lines;\nand "quotes", \u20ac 9 \U0001f9ca'
    campaign = campaign_data.campaign(platform, ads=ads)
    platform.results.set_landing_url(ME, campaign, LANDING)
    file = platform.publishing.export(ME, campaign, "ads.csv")
    assert (file.filename, file.media_type) == ("summer-sale-ads.csv", "text/csv")
    assert file.content.startswith(b"\xef\xbb\xbf")
    rows = _table(file.content)
    for row, ad, number in zip(rows, ads["variants"], (1, 2), strict=True):
        assert row["Ad"] == f"ads-{number}-v1"
        assert row["Platform"] == ad["platform"]
        assert row["Headline"] == ad["headline"]
        assert row["Primary text"] == ad["primary_text"]
        assert row["Description"] == ad.get("description", "")
        assert row["Call to action"] == ad["call_to_action"]
        assert f"utm_content=ads-{number}-v1" in row["Link"]
        assert (row["Text version"], row["Written by"]) == ("1", "AI (gemini-2.5-flash)")
    # No cell that a program reads begins like a formula.
    raw = csv.reader(io.StringIO(file.content.decode("utf-8-sig"), newline=""))
    assert not [cell for line in raw for cell in line if cell[:1] in tuple("=+-@")]


def test_the_social_calendar_file_has_every_post_on_its_day(platform: Platform) -> None:
    campaign = campaign_data.campaign(platform)
    rows = _table(platform.publishing.export(ME, campaign, "social-calendar.csv").content)
    posts = campaign_data.SOCIAL["posts"]
    assert [
        {k: row[k] for k in ("Platform", "Format", "Caption", "Visual idea")} for row in rows
    ] == [
        {
            "Platform": post["platform"],
            "Format": post["format"],
            "Caption": post["caption"],
            "Visual idea": post["visual_idea"],
        }
        for post in posts
    ]
    assert [(row["Day"], row["Date"], row["Link"]) for row in rows] == [
        ("1", "", ""),
        ("4", "", ""),
        ("11", "", ""),
    ]
    assert rows[0]["Hashtags"] == "#coldwater"
    _start(platform, campaign, date(2026, 12, 29))
    dated = platform.publishing.export(ME, campaign, "social-calendar.csv")
    days = [row["Date"] for row in _table(dated.content)]
    assert days == ["2026-12-29", "2027-01-01", "2027-01-08"]


# --------------------------------------------------------------------------- #
# iCalendar
# --------------------------------------------------------------------------- #
def test_the_calendar_file_has_every_post_and_email_on_its_day(platform: Platform) -> None:
    social = json.loads(json.dumps(campaign_data.SOCIAL))
    social["posts"][0]["caption"] = (
        "Cold; hot, or both?\nBEGIN:VEVENT\nC:\\ice " + "\U0001f9ca" * 60
    )
    campaign = campaign_data.campaign(platform, social=social)
    platform.results.set_landing_url(ME, campaign, LANDING)
    _start(platform, campaign, date(2026, 12, 29))
    file = platform.publishing.export(ME, campaign, "calendar.ics")
    assert (file.filename, file.media_type) == ("summer-sale-calendar.ics", "text/calendar")
    events = _events(file.content)
    assert [event["DTSTART;VALUE=DATE"] for event in events] == [
        *("20261229", "20261229", "20270101", "20270101", "20270108", "20270207"),
    ]
    first, email = events[0], events[1]
    assert first["DTEND;VALUE=DATE"] == "20261230"
    assert social["posts"][0]["caption"] in first["DESCRIPTION"]
    assert "#coldwater" in first["DESCRIPTION"]
    assert first["SUMMARY"].startswith(
        "Not approved: Instagram reel: Cold; hot, or both? BEGIN:VEVENT"
    )
    assert first["URL"] in first["DESCRIPTION"] and "utm_content=social-1-v1" in first["URL"]
    assert first["X-CAMPAIGN-FORGE-WRITTEN-BY"] == "AI (gemini-2.5-flash)"
    assert first["X-DIGITAL-SOURCE-TYPE"].endswith("/trainedAlgorithmicMedia")
    assert email["SUMMARY"] == "Not approved: Email: Letter 1"
    assert email["DESCRIPTION"].startswith("Subject: Letter 1\nPreview: A quick note\n\nHello.")
    assert len({event["UID"] for event in events}) == 6
    # The same file again: a program that knows the entries finds nothing new.
    assert platform.publishing.export(ME, campaign, "calendar.ics").content == file.content


def test_every_change_updates_the_entries_that_a_program_knows(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A program leaves an entry as it is unless its number and its time are higher."""
    moments = (datetime(2027, 1, 1, 0, m, tzinfo=timezone.utc) for m in itertools.count())

    def later() -> str:
        return next(moments).isoformat()

    for module in (campaign_storage, performance_storage, review_storage):
        monkeypatch.setattr(module, "now", later)
    campaign = campaign_data.campaign(platform)
    _start(platform, campaign, date(2026, 12, 29))

    def post() -> dict[str, str]:
        return _events(platform.publishing.export(ME, campaign, "calendar.ics").content)[0]

    seen = [post()]
    social = json.loads(json.dumps(campaign_data.SOCIAL))
    social["posts"][0]["caption"] = "Better words"
    campaign_data.edit(platform, campaign, "social", social)
    seen.append(post())
    assert seen[-1]["SUMMARY"] == "Not approved: Instagram reel: Better words"
    assert seen[-1]["X-CAMPAIGN-FORGE-WRITTEN-BY"].endswith("edited by a person")
    assert seen[-1]["X-DIGITAL-SOURCE-TYPE"].endswith("/compositeWithTrainedAlgorithmicMedia")
    _start(platform, campaign, date(2027, 1, 4))
    seen.append(post())
    assert seen[-1]["DTSTART;VALUE=DATE"] == "20270104"
    social_id = campaign_data.item_id(platform, campaign, "social")
    platform.launch.approve(ME, campaign, social_id, version=2)
    seen.append(post())
    assert seen[-1]["SUMMARY"] == "Instagram reel: Better words"
    platform.results.set_landing_url(ME, campaign, LANDING)
    seen.append(post())
    assert seen[-1]["URL"]
    assert len({event["UID"] for event in seen}) == 1
    for older, newer in itertools.pairwise(seen):
        assert int(older["SEQUENCE"]) < int(newer["SEQUENCE"]) < 2**31
        assert older["DTSTAMP"] < newer["DTSTAMP"]


def test_a_calendar_file_needs_real_days(platform: Platform) -> None:
    campaign = campaign_data.campaign(platform)
    with pytest.raises(ConflictError, match="Set the start date"):
        platform.publishing.export(ME, campaign, "calendar.ics")


def test_an_entry_can_have_letters_of_several_octets_and_no_link() -> None:
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    event = CalendarEvent(
        uid="1",
        day=date(2026, 12, 31),
        summary=f"{family}\x07 \u00e9" + "\u0633" * 100,
        description="",
        changed=datetime(2027, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=1))),
    )
    (read,) = _events(ics_file("N", [event]))
    assert read["SUMMARY"] == f"{family} \u00e9" + "\u0633" * 100
    # Half an hour after midnight in Rome is still the old year in UTC.
    assert read["DTSTAMP"] == "20261231T233000Z"
    assert "URL" not in read and "CATEGORIES" not in read


# --------------------------------------------------------------------------- #
# Emails
# --------------------------------------------------------------------------- #
class _Page(HTMLParser):
    def __init__(self, page: str) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.links: list[str | None] = []
        self.meta: dict[str | None, str | None] = {}
        self.text = ""
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        values = dict(attrs)
        if tag == "a":
            self.links.append(values.get("href"))
        if tag == "meta" and "name" in values:
            self.meta[values["name"]] = values.get("content")

    def handle_data(self, data: str) -> None:
        self.text += data


def test_the_emails_file_has_every_email_twice_and_a_list(platform: Platform) -> None:
    emails = json.loads(json.dumps(campaign_data.EMAILS))
    emails["emails"][0]["body"] = "Hi <b>you</b>,\nline two.\n\n- one\n- two <script>x()</script>"
    emails["emails"][0]["subject"] = 'Ice & "sun" </title><script>'
    campaign = campaign_data.campaign(platform, emails=emails)
    platform.results.set_landing_url(ME, campaign, LANDING)
    file = platform.publishing.export(ME, campaign, "emails.zip")
    assert (file.filename, file.media_type) == ("summer-sale-emails.zip", "application/zip")
    with zipfile.ZipFile(io.BytesIO(file.content)) as archive:
        assert archive.testzip() is None
        texts = {name: archive.read(name).decode("utf-8") for name in archive.namelist()}
    assert sorted(texts) == sorted(
        ["emails.json", *(f"email-{n}.{form}" for n in (1, 2, 3) for form in ("html", "txt"))]
    )
    contents = json.loads(texts["emails.json"])
    assert (contents["written_by"], contents["simulated"]) == ("AI (gemini-2.5-flash)", False)
    for number, (email, listed) in enumerate(
        zip(emails["emails"], contents["emails"], strict=True), 1
    ):
        assert listed["files"] == [f"email-{number}.html", f"email-{number}.txt"]
        assert (listed["subject"], listed["send_day"]) == (email["subject"], email["send_day"])
        plain = texts[f"email-{number}.txt"].replace("\r\n", "\n")
        assert plain == (
            f"Subject: {email['subject']}\nPreview: {email['preview_text']}\n\n{email['body']}\n\n"
            f"{email['call_to_action']}: {listed['link']}\n"
        )
        page = _Page(texts[f"email-{number}.html"])
        assert page.links == [listed["link"]] and email["subject"] in page.text
        assert email["preview_text"] in page.text and email["call_to_action"] in page.text
        assert not {"script", "img", "iframe", "link"} & set(page.tags)
        assert page.meta["written-by"] == "AI (gemini-2.5-flash)"
        assert str(page.meta["digital-source-type"]).endswith("/trainedAlgorithmicMedia")
    first = _Page(texts["email-1.html"])
    assert "Hi <b>you</b>," in first.text and "two <script>x()</script>" in first.text
    assert first.tags.count("li") == 2 and "br" in first.tags


def test_an_email_without_a_landing_page_has_no_link(platform: Platform) -> None:
    emails = json.loads(json.dumps(campaign_data.EMAILS))
    emails["emails"][0]["preview_text"] = ""
    campaign = campaign_data.campaign(platform, emails=emails, provider="fake")
    content = platform.publishing.export(ME, campaign, "emails.zip").content
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        whole = archive.read("email-1.html").decode()
        plain = archive.read("email-1.txt").decode()
        contents = json.loads(archive.read("emails.json"))
    page = _Page(whole)
    assert page.links == [] and "Take a look" in page.text
    assert "lang=" not in whole  # the brief names no language, so nobody knows it
    assert plain.startswith("Subject: Letter 1\r\n\r\nHello.") and plain.endswith("Take a look\r\n")
    assert contents["emails"][0]["link"] is None
    # The offline demo is no model, so nothing says that one wrote this.
    assert (contents["simulated"], contents["digital_source_type"]) == (True, None)
    assert page.meta["written-by"] == "the offline demo"
    assert "digital-source-type" not in page.meta


def test_the_same_files_give_the_same_archive() -> None:
    moment = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    assert zip_file({"a.txt": "x"}, moment) == zip_file({"a.txt": "x"}, moment)


# --------------------------------------------------------------------------- #
# Every file
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("file", FILES)
def test_a_campaign_without_texts_has_no_files(platform: Platform, file: Any) -> None:
    created = platform.campaigns.create(
        ME, name="Empty", workflow="ad-pack", brief=campaign_data.BRIEF
    )
    with pytest.raises(ConflictError, match="to export yet"):
        platform.publishing.export(ME, created.id, file)


@pytest.mark.parametrize(
    ("name", "stem"),
    [
        ("CON", "con-campaign"),
        ('a/b\\c:d*e?"<>|', "a-b-c-d-e"),
        ("..", "campaign"),
        ("\u0633\u06cc\u0644", "campaign"),
        ("x" * 100, "x" * 60),
    ],
)
def test_file_names_work_on_windows(platform: Platform, name: str, stem: str) -> None:
    campaign = campaign_data.campaign(platform, name=name)
    assert platform.publishing.export(ME, campaign, "ads.csv").filename == f"{stem}-ads.csv"
    assert platform.campaigns.export(ME, campaign, "md").filename == f"{stem}.md"


@pytest.mark.parametrize("file", FILES)
def test_a_tenant_gets_only_its_own_files(platform: Platform, file: Any) -> None:
    campaign = campaign_data.campaign(platform)
    with pytest.raises(NotFoundError):
        platform.publishing.export(OTHER, campaign, file)


# --------------------------------------------------------------------------- #
# Where a text comes from
# --------------------------------------------------------------------------- #
def test_the_full_export_says_who_wrote_each_text(platform: Platform) -> None:
    campaign = campaign_data.campaign(platform)
    campaigns = platform.campaigns
    written = _Page(campaigns.export(ME, campaign, "html").text)
    assert str(written.meta["digital-source-type"]).endswith("/trainedAlgorithmicMedia")
    assert "written by AI (gemini-2.5-flash)" in written.text
    ads = json.loads(json.dumps(campaign_data.ADS))
    ads["variants"][0]["headline"] = "My words"
    campaign_data.edit(platform, campaign, "ads", ads)
    edited = _Page(campaigns.export(ME, campaign, "html").text)
    assert str(edited.meta["digital-source-type"]).endswith("/compositeWithTrainedAlgorithmicMedia")
    ads_id = campaign_data.item_id(platform, campaign, "ads")
    campaigns.restore(ME, campaign, ads_id, number=1, base=2)
    texts = {
        text["name"]: text
        for text in json.loads(campaigns.export(ME, campaign, "json").text)["content"]
    }
    assert texts["ads"]["written_by"] == "AI (gemini-2.5-flash), restored from version 1"
    # A restored text is as much the model's as it was before.
    assert texts["ads"]["digital_source_type"].endswith("/trainedAlgorithmicMedia")
    assert texts["copy"]["digital_source_type"].endswith("/trainedAlgorithmicMedia")
    campaigns.restore(ME, campaign, ads_id, number=2, base=3)
    again = json.loads(campaigns.export(ME, campaign, "json").text)["content"]
    ads_again = next(text for text in again if text["name"] == "ads")
    assert ads_again["written_by"] == "AI, edited by a person, restored from version 2"
    assert ads_again["digital_source_type"].endswith("/compositeWithTrainedAlgorithmicMedia")
    demo = campaign_data.campaign(platform, provider="fake")
    page = _Page(campaigns.export(ME, demo, "html").text)
    assert "digital-source-type" not in page.meta and "SIMULATED" in page.text


def test_a_text_that_a_person_changed_at_the_approval_is_not_only_the_models(
    platform: Platform,
) -> None:
    campaign = campaign_data.campaign(platform)
    ads_id = campaign_data.item_id(platform, campaign, "ads")
    version = platform.campaigns.content(ME, campaign, ads_id).version
    assert (written_by(version), source_type(version)) == ("AI (gemini-2.5-flash)", BY_A_MODEL)
    person = ProducedBy(agent_id="human", agent_version="edit")
    changed = version.model_copy(
        update={"artifact": version.artifact.model_copy(update={"produced_by": person})}
    )
    assert (written_by(changed), source_type(changed)) == ("AI, edited by a person", BY_BOTH)


def test_a_copied_text_keeps_its_author(platform: Platform) -> None:
    source = campaign_data.campaign(platform)
    copy_id = campaign_data.item_id(platform, source, "copy")
    text = platform.campaigns.content(ME, source, copy_id).version
    data = {**text.artifact.data, "tagline": "Water, all day"}
    platform.campaigns.edit(ME, source, copy_id, base=1, data=data)
    copy = platform.manager.duplicate(ME, source, texts=True).id
    texts = {t.item.name: t.version for t in platform.campaigns.view(ME, copy).content}
    assert (written_by(texts["ads"]), source_type(texts["ads"])) == (
        "AI (gemini-2.5-flash)",
        BY_A_MODEL,
    )
    assert (written_by(texts["copy"]), source_type(texts["copy"])) == (
        "AI, edited by a person",
        BY_BOTH,
    )


# --------------------------------------------------------------------------- #
# Which texts are approved (ADR-049)
# --------------------------------------------------------------------------- #
def test_every_file_says_whether_a_text_is_approved(platform: Platform) -> None:
    campaign = campaign_data.campaign(platform)

    def told() -> list[object]:
        files = {
            name: _table(platform.publishing.export(ME, campaign, name).content)
            for name in ("ads.csv", "social-calendar.csv")
        }
        return [
            *({row["Approval"] for row in rows} for rows in files.values()),
            _listed(platform, campaign)["review"],
        ]

    assert told() == [{"not approved"}, {"not approved"}, "draft"]
    for name in ("ads", "social", "email"):
        text = campaign_data.item_id(platform, campaign, name)
        platform.launch.approve(ME, campaign, text, version=1)
    assert told() == [{"approved"}, {"approved"}, "approved"]
    # A new version needs an approval of its own.
    ads = json.loads(json.dumps(campaign_data.ADS))
    ads["variants"][0]["headline"] = "My words"
    campaign_data.edit(platform, campaign, "ads", ads)
    assert told() == [{"not approved"}, {"approved"}, "approved"]


def test_the_full_export_says_whether_each_text_is_approved(platform: Platform) -> None:
    campaign = campaign_data.campaign(platform)
    text = campaign_data.item_id(platform, campaign, "ads")
    platform.launch.approve(ME, campaign, text, version=1)
    export = platform.campaigns.export
    content = json.loads(export(ME, campaign, "json").text)["content"]
    assert {entry["name"]: entry["review"] for entry in content} == {
        "copy": "draft",
        "ads": "approved",
        "social": "draft",
        "email": "draft",
    }
    lines = [line for line in export(ME, campaign, "md").text.split("\n") if "written by" in line]
    assert [line.endswith("(gemini-2.5-flash). Approved._") for line in lines].count(True) == 1
    assert [line.endswith("(gemini-2.5-flash). Not approved._") for line in lines].count(True) == 3
    page = _Page(export(ME, campaign, "html").text).text
    assert (page.count(". Approved."), page.count(". Not approved.")) == (1, 3)


def test_a_text_that_nobody_publishes_needs_no_approval(tmp_path: Path) -> None:
    with contextlib.closing(_platform(tmp_path)) as platform:
        campaign = _new(platform, workflow="full-campaign")
        _generate(platform, campaign)
        content = json.loads(platform.campaigns.export(ME, campaign, "json").text)["content"]
        assert {entry["name"] for entry in content if entry["review"] is None} == {
            "plan",
            "visuals",
        }
        text = platform.campaigns.export(ME, campaign, "md").text
        assert text.count(". Not approved._") == len(content) - 2


# --------------------------------------------------------------------------- #
# Texts that a run took over from an earlier one (ADR-051)
# --------------------------------------------------------------------------- #
def _listed(platform: Platform, campaign: str) -> dict[str, Any]:
    archive = platform.publishing.export(ME, campaign, "emails.zip").content
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        contents: dict[str, Any] = json.loads(files.read("emails.json"))
        return contents


def _run_with(platform: Platform, campaign: str, **changes: Any) -> dict[str, int]:
    """Change the brief, run what it needs, and return the newest version of every text."""
    view = platform.campaigns.view(ME, campaign)
    brief = view.campaign.brief.model_copy(update=changes)
    platform.campaigns.update(ME, campaign, revision=view.campaign.revision, brief=brief)
    published = _generate(platform, campaign)
    return {content.item.name: content.version.number for content in published.content}


def test_files_and_the_calendar_know_a_text_that_a_run_took_over(tmp_path: Path) -> None:
    with contextlib.closing(_platform(tmp_path)) as platform:
        campaign = _new(platform, workflow="full-campaign")
        _generate(platform, campaign)
        platform.results.set_landing_url(ME, campaign, "https://example.com")
        first = _listed(platform, campaign)
        assert (first["version"], first["written_by"]) == (1, "the offline demo")

        # Other channels need other ads and posts. The emails stay as the first run wrote them.
        versions = _run_with(platform, campaign, channels=["linkedin", "email"])
        assert (versions["ads"], versions["social"], versions["email"]) == (2, 2, 1)
        assert _listed(platform, campaign) == first
        view = platform.publishing.view(ME, campaign)
        tags = {str(entry.tag) for entry in view.entries}
        assert {"ads-1-v2", "social-1-v2", "email-1-v1"} <= tags
        assert {e.tag.version for e in view.calendar() if e.part.kind == "post"} == {2}

        # A person's emails are taken over as theirs.
        emails = platform.campaigns.content(
            ME, campaign, campaign_data.item_id(platform, campaign, "email")
        ).version.artifact.data
        campaign_data.edit(platform, campaign, "email", {**emails, "name": "My letters"})
        assert _run_with(platform, campaign, channels=["facebook", "email"])["email"] == 2
        theirs = _listed(platform, campaign)
        assert (theirs["sequence"], theirs["version"]) == ("My letters", 2)
        assert theirs["written_by"] == "the offline demo, edited by a person"


def test_a_text_that_a_run_brings_back_says_when_it_was_written(tmp_path: Path) -> None:
    with contextlib.closing(_platform(tmp_path)) as platform:
        campaign = _new(platform)
        _generate(platform, campaign)
        first = _listed(platform, campaign)
        assert _run_with(platform, campaign, tone="calm")["email"] == 2
        assert _listed(platform, campaign)["written_at"] > first["written_at"]
        # The brief is what it was, so the first text is right again. Nobody wrote it anew.
        assert _run_with(platform, campaign, tone=BRIEF.tone)["email"] == 3
        again = _listed(platform, campaign)
        assert again["written_by"] == "the offline demo, restored from version 1"
        assert (again["version"], again["written_at"]) == (3, first["written_at"])
        assert again["emails"][0]["tag"] == "email-1-v3"
