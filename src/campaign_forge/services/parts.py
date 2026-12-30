"""What a deliverable consists of: the ads, posts and emails that are published one by one.

A calendar entry, a tagged link and a line in the results all stand for one of them. It is
named by its text, the version and its place in that version. A version never changes, so the
name keeps its meaning.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from ..agents.fields import clip
from ..agents.schemas import (
    ADS_KIND,
    EMAIL_KIND,
    SOCIAL_KIND,
    AdPack,
    EmailSequence,
    SocialCalendar,
)
from ..domain.artifacts import Artifact

PartKind = Literal["ad", "post", "email"]


@dataclass(frozen=True)
class Part:
    kind: PartKind
    #: Its place in the version, from 1, as the pages count.
    number: int
    #: Its place in the data, such as ``posts.3``.
    path: str
    channel: str
    #: The first words of it, to recognise it by.
    label: str
    #: The day of the campaign, from 1. Ads have none.
    day: int | None = None
    #: What it is in its channel, such as a reel. Empty when the channel says enough.
    format: str = ""


def parts_of(artifact: Artifact) -> list[Part]:
    """The parts of a deliverable in their order. Empty for one that is published as a whole."""
    if artifact.kind == ADS_KIND:
        return [
            Part("ad", n, f"variants.{n - 1}", ad.platform, clip(ad.headline, 80))
            for n, ad in enumerate(artifact.as_model(AdPack).variants, 1)
        ]
    if artifact.kind == SOCIAL_KIND:
        return [
            Part(
                "post",
                n,
                f"posts.{n - 1}",
                post.platform,
                clip(post.caption, 80),
                day=post.day,
                format=post.format,
            )
            for n, post in enumerate(artifact.as_model(SocialCalendar).posts, 1)
        ]
    if artifact.kind == EMAIL_KIND:
        return [
            # The first email goes out on day 0 after the start, which is the first day.
            Part(
                "email",
                n,
                f"emails.{n - 1}",
                "Email",
                clip(email.subject, 80),
                day=email.send_day + 1,
            )
            for n, email in enumerate(artifact.as_model(EmailSequence).emails, 1)
        ]
    return []


@dataclass(frozen=True)
class Tag:
    """The name of a part in the address of a link and in an import: ``ads-2-v3``."""

    #: The name of the content item: the same as its output in the workflow.
    item: str
    part: int
    version: int

    def __str__(self) -> str:
        return f"{self.item}-{self.part}-v{self.version}"


#: What a tag looks like, also for a service that filters by it. The name of an output of a
#: workflow has at most 60 characters.
TAG_PATTERN = r"([a-z][a-z0-9_]{0,59})-([1-9][0-9]{0,3})-v([1-9][0-9]{0,3})"
_TAG_RE = re.compile(TAG_PATTERN, re.ASCII)


def read_tag(text: str) -> Tag | None:
    """The part that a cell names, or ``None`` if it is something else."""
    match = _TAG_RE.fullmatch(text.strip().casefold())
    return Tag(match[1], int(match[2]), int(match[3])) if match else None
