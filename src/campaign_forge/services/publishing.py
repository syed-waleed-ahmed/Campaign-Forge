"""What a team needs to publish a campaign: links, a calendar, and files for other tools.

Everything is made from the newest version of each text and is not stored (ADR-057). Ads,
posts and emails are published one by one; other texts are in the full export.
"""

from __future__ import annotations

import html
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from ..agents.fields import prose
from ..agents.schemas import (
    ADS_KIND,
    EMAIL_KIND,
    SOCIAL_KIND,
    AdPack,
    Email,
    EmailSequence,
    SocialCalendar,
)
from ..domain.campaign import Campaign, ContentVersion
from ..domain.origin import source_type, written_by
from ..domain.scope import Scope
from ..exceptions import ConflictError
from ..exports import markdown_to_html
from ..models import slugify
from .campaigns import CampaignService, Content
from .files import CalendarEvent, csv_file, ics_file, zip_file
from .links import tagged_link
from .parts import Part, Tag, parts_of
from .results import ResultsService

ExportFile = Literal["ads.csv", "social-calendar.csv", "calendar.ics", "emails.zip"]
_MEDIA_TYPES: dict[ExportFile, str] = {
    "ads.csv": "text/csv",
    "social-calendar.csv": "text/csv",
    "calendar.ics": "text/calendar",
    "emails.zip": "application/zip",
}
_NO_DATE = "A calendar file needs real dates. Set the start date of the campaign first."


@dataclass(frozen=True)
class Entry:
    """An ad, a post or an email of the campaign, in the newest version of its text."""

    content: Content
    part: Part
    tag: Tag
    #: The tagged address of the landing page. Empty as long as there is none.
    link: str
    #: The real day. ``None`` without a start date, and for ads.
    date: date | None


@dataclass(frozen=True)
class Publication:
    """Everything that is published one by one, in the order of the texts."""

    campaign: Campaign
    landing_url: str
    start: date | None
    entries: tuple[Entry, ...]

    def calendar(self) -> list[Entry]:
        """The entries that have a day, by day."""
        dated = [entry for entry in self.entries if entry.part.day is not None]
        return sorted(dated, key=lambda entry: entry.part.day or 0)


@dataclass(frozen=True)
class Download:
    filename: str
    media_type: str
    content: bytes


class PublishingService:
    def __init__(self, campaigns: CampaignService, results: ResultsService) -> None:
        self._campaigns = campaigns
        self._results = results

    def view(self, scope: Scope, campaign_id: str) -> Publication:
        view = self._campaigns.view(scope, campaign_id)
        landing = self._results.landing_url(scope, campaign_id)
        start = view.campaign.dates.start
        entries = []
        for content in view.content:
            for part in parts_of(content.version.artifact):
                tag = Tag(content.item.name, part.number, content.version.number)
                day = start + timedelta(days=part.day - 1) if start and part.day else None
                link = tagged_link(landing, view.campaign.name, tag, part) if landing else ""
                entries.append(Entry(content, part, tag, link, day))
        return Publication(view.campaign, landing, start, tuple(entries))

    def export(self, scope: Scope, campaign_id: str, file: ExportFile) -> Download:
        """One file for another program.

        Raises:
            ConflictError: if the campaign has nothing to put in it yet.
        """
        published = self.view(scope, campaign_id)
        content = {
            "ads.csv": _ads_csv,
            "social-calendar.csv": _social_csv,
            "calendar.ics": _calendar_ics,
            "emails.zip": _emails_zip,
        }[file](published)
        return Download(f"{slugify(published.campaign.name)}-{file}", _MEDIA_TYPES[file], content)


def _of_kind(published: Publication, kind: str, name: str) -> list[Entry]:
    entries = [e for e in published.entries if e.content.item.kind == kind]
    if not entries:
        raise ConflictError(f"This campaign has no {name} to export yet.")
    return entries


#: The last columns of both CSV files: where the text comes from, and if it may go out.
_ORIGIN = ("Text version", "Written by", "Written on", "Approval")


def _origin(content: Content) -> tuple[object, ...]:
    version = content.version
    return (
        version.number,
        written_by(version),
        f"{_written_at(version):%Y-%m-%d}",
        "approved" if content.approval else "not approved",
    )


def _written_at(version: ContentVersion) -> datetime:
    """When the text was written. A restored version is newer than its text."""
    return version.artifact.created_at


def _ads_csv(published: Publication) -> bytes:
    entries = _of_kind(published, ADS_KIND, "ads")
    content = entries[0].content
    ads = content.version.artifact.as_model(AdPack).variants
    return csv_file(
        [
            "Ad",
            "Platform",
            "Headline",
            "Primary text",
            "Description",
            "Call to action",
            "Link",
            *_ORIGIN,
        ],
        (
            (
                str(entry.tag),
                ad.platform,
                ad.headline,
                ad.primary_text,
                ad.description,
                ad.call_to_action,
                entry.link,
                *_origin(content),
            )
            for entry, ad in zip(entries, ads, strict=True)
        ),
    )


def _social_csv(published: Publication) -> bytes:
    entries = _of_kind(published, SOCIAL_KIND, "social posts")
    content = entries[0].content
    posts = content.version.artifact.as_model(SocialCalendar).posts
    return csv_file(
        [
            "Post",
            "Day",
            "Date",
            "Platform",
            "Format",
            "Caption",
            "Hashtags",
            "Visual idea",
            "Link",
            *_ORIGIN,
        ],
        (
            (
                str(entry.tag),
                post.day,
                entry.date.isoformat() if entry.date else None,
                post.platform,
                post.format,
                post.caption,
                " ".join(post.hashtags),
                post.visual_idea,
                entry.link,
                *_origin(content),
            )
            for entry, post in zip(entries, posts, strict=True)
        ),
    )


def _calendar_ics(published: Publication) -> bytes:
    entries = published.calendar()
    if not entries:
        raise ConflictError("This campaign has no posts and no emails to export yet.")
    dated = [(entry, entry.date) for entry in entries if entry.date]
    if not dated:
        raise ConflictError(_NO_DATE)
    return ics_file(published.campaign.name, _events(dated, published.campaign.updated_at))


def _events(entries: Iterable[tuple[Entry, date]], changed: datetime) -> Iterable[CalendarEvent]:
    for entry, day in entries:
        content, part = entry.content, entry.part
        version = content.version
        kind = "Email" if part.kind == "email" else f"{part.channel} {part.format}"
        warning = "" if content.approval else "Not approved: "
        yield CalendarEvent(
            # The same for every version, so that a new export updates what is there.
            uid=f"{content.item.id}-{part.number}@campaign-forge",
            day=day,
            summary=f"{warning}{kind}: {part.label}",
            description=_whole_text(entry),
            changed=changed,
            url=entry.link,
            category="Email" if part.kind == "email" else "Social post",
            extra={
                "X-CAMPAIGN-FORGE-WRITTEN-BY": written_by(version),
                **({"X-DIGITAL-SOURCE-TYPE": term} if (term := source_type(version)) else {}),
            },
        )


def _whole_text(entry: Entry) -> str:
    """The text to publish on that day, to copy from the calendar."""
    artifact, place = entry.content.version.artifact, entry.part.number - 1
    if entry.part.kind == "email":
        return _email_text(artifact.as_model(EmailSequence).emails[place], entry.link)
    post = artifact.as_model(SocialCalendar).posts[place]
    parts = [
        post.caption,
        " ".join(post.hashtags),
        entry.link,
        f"Visual idea: {post.visual_idea}",
    ]
    return "\n\n".join(part for part in parts if part)


def _email_text(email: Email, link: str) -> str:
    head = [f"Subject: {email.subject}"]
    if email.preview_text:
        head.append(f"Preview: {email.preview_text}")
    action = f"{email.call_to_action}: {link}" if link else email.call_to_action
    return "\n\n".join(["\n".join(head), email.body, action])


def _email_html(email: Email, link: str, version: ContentVersion) -> str:
    """The email as a page of its own: plain, without scripts, and nothing loaded."""
    origin = f'<meta name="written-by" content="{html.escape(written_by(version))}">\n'
    if term := source_type(version):
        origin += f'<meta name="digital-source-type" content="{term}">\n'
    language = version.artifact.language
    lang = f' lang="{html.escape(language)}"' if language else ""
    action = html.escape(email.call_to_action)
    if link:
        action = f'<a href="{html.escape(link)}">{action}</a>'
    preview = (
        f'<div style="display:none">{html.escape(email.preview_text)}</div>\n'
        if email.preview_text
        else ""
    )
    return (
        f'<!doctype html>\n<html{lang}>\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"{origin}<title>{html.escape(email.subject)}</title>\n</head>\n"
        '<body style="font-family:Arial,sans-serif;font-size:16px;line-height:1.5;'
        'max-width:600px;margin:0 auto;padding:16px">\n'
        f"{preview}{markdown_to_html(prose(email.body))}<p><strong>{action}</strong></p>\n"
        "</body>\n</html>\n"
    )


def _emails_zip(published: Publication) -> bytes:
    entries = _of_kind(published, EMAIL_KIND, "emails")
    content = entries[0].content
    version = content.version
    sequence = version.artifact.as_model(EmailSequence)
    files: dict[str, str] = {}
    listed = []
    for entry, email in zip(entries, sequence.emails, strict=True):
        name = f"email-{entry.part.number}"
        files[f"{name}.html"] = _email_html(email, entry.link, version)
        # Mail tools and Windows editors expect this line ending in a text file.
        files[f"{name}.txt"] = _email_text(email, entry.link).replace("\n", "\r\n") + "\r\n"
        listed.append(
            {
                "files": [f"{name}.html", f"{name}.txt"],
                "send_day": email.send_day,
                "date": entry.date.isoformat() if entry.date else None,
                "subject": email.subject,
                "preview_text": email.preview_text,
                "purpose": email.purpose,
                "link": entry.link or None,
                "tag": str(entry.tag),
            }
        )
    contents = {
        "campaign": published.campaign.name,
        "sequence": sequence.name,
        "version": version.number,
        "written_by": written_by(version),
        "digital_source_type": source_type(version) or None,
        "simulated": version.simulated,
        "written_at": _written_at(version).isoformat(),
        "review": content.review_status,
        "emails": listed,
    }
    files["emails.json"] = json.dumps(contents, indent=2, ensure_ascii=True) + "\n"
    return zip_file(files, version.created_at)
