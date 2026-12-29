"""Contracts of the campaign content: core copy, ads, social calendar and email sequence."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from ..channels import ASKED_CHANNELS, fits, takes_ads, takes_posts
from ..fields import (
    ByCode,
    FieldProblems,
    LeftOut,
    Long,
    OnBrand,
    Short,
    Text,
    banned_in,
    cell,
    clip,
    context_of,
    item_places,
    left_out_markdown,
    may_leave_out,
    prose,
    repeat_problems,
)

CORE_COPY_KIND = "content.core_copy@1"
ADS_KIND = "content.ads@1"
SOCIAL_KIND = "content.social@1"
EMAIL_KIND = "content.email_sequence@1"
_HASHTAG_RE = re.compile(r"[^\w]+", re.UNICODE)


class CoreCopy(OnBrand):
    tagline: Short
    primary_message: Long
    headlines: list[Short] = Field(min_length=3, max_length=5)
    body_copy: Long
    call_to_action: Short

    def digest(self) -> str:
        return (
            f"Tagline: {self.tagline}\nPrimary message: {clip(self.primary_message, 300)}\n"
            f"Headlines: {' | '.join(self.headlines)}\nCall to action: {self.call_to_action}"
        )

    def to_markdown(self) -> str:
        headlines = "\n".join(f"- {h}" for h in self.headlines)
        return (
            f"**Tagline:** {self.tagline}\n\n**Primary message:** {self.primary_message}\n\n"
            f"**Headlines:**\n{headlines}\n\n**Body copy:** {prose(self.body_copy)}\n\n"
            f"**Call to action:** {self.call_to_action}"
        )


#: X refuses a longer post.
X_POST_LIMIT = 280

#: Character limits by platform. "hard" limits are enforced (the repair loop asks
#: the model to shorten); "recommended" limits only produce warnings. These are the
#: commonly documented limits; verify a platform's current rules before publishing.
PLATFORM_LIMITS: dict[str, dict[str, tuple[int, Literal["hard", "recommended"]]]] = {
    "google_search": {"headline": (30, "hard"), "description": (90, "hard")},
    "meta": {"headline": (40, "recommended"), "primary_text": (125, "recommended")},
    "linkedin": {"headline": (70, "recommended"), "primary_text": (150, "recommended")},
    "x": {"primary_text": (X_POST_LIMIT, "hard")},
    "tiktok": {"primary_text": (100, "recommended")},
}


@dataclass(frozen=True)
class PlatformNames:
    """How people name a platform. The same table tells the web app which limits an ad has."""

    #: The names to offer.
    names: tuple[str, ...]
    #: Lower-case text that a name has in it.
    contains: tuple[str, ...]
    #: Lower-case names that mean it only as a whole.
    equals: tuple[str, ...] = ()

    def match(self, name: str) -> bool:
        value = name.casefold()
        return value in self.equals or any(part in value for part in self.contains)


#: The first one that matches a name is the platform. The keys are those of PLATFORM_LIMITS.
PLATFORM_NAMES: dict[str, PlatformNames] = {
    "google_search": PlatformNames(("Google Search",), ("google",), ("search", "sem", "ppc")),
    "meta": PlatformNames(("Facebook", "Instagram"), ("facebook", "instagram", "meta")),
    "linkedin": PlatformNames(("LinkedIn",), ("linkedin",)),
    "x": PlatformNames(("X",), ("twitter",), ("x",)),
    "tiktok": PlatformNames(("TikTok",), ("tiktok",)),
}


def platform_key(name: str) -> str | None:
    """Map a free-form platform or channel name to a key in :data:`PLATFORM_LIMITS`."""
    return next((key for key, names in PLATFORM_NAMES.items() if names.match(name)), None)


#: A pack with fewer ads than this is refused, also when others were left out.
MIN_ADS = 2


def _other_channel(platform: str, info: ValidationInfo, takes: Callable[[str], bool]) -> str:
    """What is wrong with a platform that the writer was not asked for ("" when it was).

    Only for the answer of a model: a person may write a post for anything.
    """
    asked = context_of(info).get(ASKED_CHANNELS)
    if not asked or fits(platform, asked, takes):
        return ""
    return f"is not for one of these channels: {', '.join(asked)}"


class AdVariant(BaseModel):
    platform: Short
    headline: Text
    primary_text: Long
    description: str = Field(default="", max_length=800)
    call_to_action: Short
    warnings: ByCode[list[str]] = Field(default_factory=list)

    def over(self, kind: Literal["hard", "recommended"]) -> dict[str, str]:
        """The fields over a limit of this kind, each with "headline is 31 characters; ..."."""
        limits = PLATFORM_LIMITS.get(platform_key(self.platform) or "", {})
        return {
            field: f"{field} is {length} characters; the limit is {limit}"
            for field, (limit, limit_kind) in limits.items()
            if limit_kind == kind and (length := len(str(getattr(self, field)))) > limit
        }


class AdPack(BaseModel):
    variants: list[AdVariant] = Field(min_length=MIN_ADS, max_length=12)
    left_out: LeftOut = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_limits(self, info: ValidationInfo) -> AdPack:
        found = [
            (
                v,
                [
                    *v.over("hard").values(),
                    *filter(
                        None,
                        [_other_channel(v.platform, info, takes_ads), banned_in(v, info)],
                    ),
                ],
            )
            for v in self.variants
        ]
        kept = [v for v, problems in found if not problems]
        repeated = repeat_problems(self, info)
        if len(kept) < len(self.variants) or repeated:
            if not may_leave_out(info) or len(kept) < MIN_ADS:
                too_long = any(v.over("hard") for v in self.variants)
                raise FieldProblems(
                    ("shorten these fields: " if too_long else "rewrite these ads: ")
                    + "; ".join(
                        [
                            *(
                                f"variant {number} ({v.platform}) {problem}"
                                for number, (v, problems) in enumerate(found, 1)
                                for problem in problems
                            ),
                            *repeated,
                        ]
                    ),
                    item_places("variants", self.variants, info, lambda v: v.over("hard")),
                )
            self.left_out = [
                f'{v.platform} ad "{clip(v.headline, 80)}": {"; ".join(problems)}'
                for v, problems in found
                if problems
            ]
            self.variants = kept
        for number, variant in enumerate(self.variants, 1):
            variant.warnings = [
                f"variant {number} ({variant.platform}) {problem} (recommended)"
                for problem in variant.over("recommended").values()
            ]
        return self

    def digest(self) -> str:
        return "\n".join(f"- {v.platform}: {clip(v.headline, 80)}" for v in self.variants)

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {cell(v.platform)} | {cell(v.headline)} | {cell(v.primary_text)} | "
            f"{cell(v.description) or '-'} | {cell(v.call_to_action)} | "
            f"{cell('; '.join(v.warnings)) or '-'} |"
            for v in self.variants
        )
        return (
            "| Platform | Headline | Primary text | Description | CTA | Notes |\n"
            "| --- | --- | --- | --- | --- | --- |\n" + rows + left_out_markdown(self.left_out)
        )


class SocialPost(BaseModel):
    platform: Short
    day: int = Field(ge=1)
    format: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    caption: Long
    hashtags: list[str] = Field(default_factory=list, max_length=12)
    visual_idea: Text
    week: ByCode[int | None] = None

    @field_validator("hashtags", mode="before")
    @classmethod
    def _normalise_hashtags(cls, value: Any) -> list[str]:
        items = value.split() if isinstance(value, str) else list(value or [])
        tags: list[str] = []
        for item in items:
            tag = _HASHTAG_RE.sub("", str(item))
            if tag and f"#{tag}".casefold() not in {t.casefold() for t in tags}:
                tags.append(f"#{tag}")
        return tags


#: A calendar with fewer posts than this is refused, also when others were left out.
MIN_POSTS = 3
#: Without a duration in the brief, a calendar has this many weeks.
CALENDAR_WEEKS = 2
MAX_CALENDAR_WEEKS = 4


def calendar_weeks(duration_weeks: int | None) -> int:
    """The weeks of the social calendar for a campaign of this length: its first ones.

    Chosen by code so the prompt and the output contract can never disagree.
    """
    return min(duration_weeks or CALENDAR_WEEKS, MAX_CALENDAR_WEEKS)


class SocialCalendar(BaseModel):
    weeks: int = Field(ge=1, le=MAX_CALENDAR_WEEKS)
    posts: list[SocialPost] = Field(min_length=MIN_POSTS, max_length=20)
    left_out: LeftOut = Field(default_factory=list)

    def _over(self, post: SocialPost) -> dict[str, str]:
        """The fields of this post that do not fit the calendar or the platform."""
        problems = {}
        if post.day > self.weeks * 7:
            problems["day"] = f"is outside the {self.weeks}-week calendar"
        if platform_key(post.platform) == "x" and len(post.caption) > X_POST_LIMIT:
            problems["caption"] = f"is {len(post.caption)} characters; the limit is {X_POST_LIMIT}"
        return problems

    def _problem(self, post: SocialPost, info: ValidationInfo) -> str:
        """Why this post cannot be published as planned ("" when it can)."""
        other = _other_channel(post.platform, info, takes_posts)
        return " and ".join(
            filter(None, [*self._over(post).values(), other, banned_in(post, info)])
        )

    @model_validator(mode="after")
    def _derive(self, info: ValidationInfo) -> SocialCalendar:
        if duration := context_of(info).get("duration_weeks"):
            self.weeks = calendar_weeks(duration)
        refused = [(p, problem) for p in self.posts if (problem := self._problem(p, info))]
        repeated = repeat_problems(self, info)
        if refused or repeated:
            kept = [p for p in self.posts if not self._problem(p, info)]
            if not may_leave_out(info) or len(kept) < MIN_POSTS:
                raise FieldProblems(
                    "; ".join(
                        [
                            *(f"post on day {p.day} for {p.platform} {why}" for p, why in refused),
                            *repeated,
                        ]
                    ),
                    item_places(
                        "posts",
                        self.posts,
                        info,
                        lambda p: {name: f"{name} {why}" for name, why in self._over(p).items()},
                    ),
                )
            self.left_out = [
                f'{p.platform} post on day {p.day} "{clip(p.caption, 80)}": {why}'
                for p, why in refused
            ]
            self.posts = kept
        for post in self.posts:
            post.week = (post.day - 1) // 7 + 1
        self.posts.sort(key=lambda p: (p.day, p.platform.casefold()))
        return self

    def digest(self) -> str:
        platforms = sorted({p.platform for p in self.posts})
        return f"{len(self.posts)} posts over {self.weeks} week(s) on {', '.join(platforms)}"

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {p.week} | {p.day} | {cell(p.platform)} | {cell(p.format)} | "
            f"{cell(p.caption)} | "
            f"{cell(' '.join(p.hashtags)) or '-'} | {cell(p.visual_idea)} |"
            for p in self.posts
        )
        return (
            "| Week | Day | Platform | Format | Caption | Hashtags | Visual idea |\n"
            "| --- | --- | --- | --- | --- | --- | --- |\n"
            + rows
            + left_out_markdown(self.left_out)
        )


#: Mail programs cut a longer subject or preview text off.
EMAIL_RECOMMENDED = {"subject": 60, "preview_text": 90}
MAX_SEND_DAY = 60


def last_send_day(duration_weeks: int) -> int:
    """The last day on which a campaign of this length sends an email (0 is the first day)."""
    return min(duration_weeks * 7 - 1, MAX_SEND_DAY)


class Email(BaseModel):
    send_day: int = Field(ge=0, le=MAX_SEND_DAY)
    purpose: Text
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    preview_text: str = Field(default="", max_length=200)
    body: Long
    call_to_action: Short
    warnings: ByCode[list[str]] = Field(default_factory=list)


class EmailSequence(OnBrand):
    name: Short
    emails: list[Email] = Field(min_length=3, max_length=6)

    @model_validator(mode="after")
    def _derive(self, info: ValidationInfo) -> EmailSequence:
        self.emails.sort(key=lambda e: e.send_day)
        if duration := context_of(info).get("duration_weeks"):
            last = last_send_day(duration)
            if late := [str(e.send_day) for e in self.emails if e.send_day > last]:
                raise ValueError(
                    f"the campaign ends on day {last}, but emails are sent on day "
                    f"{', '.join(late)}; choose earlier days"
                )
        for email in self.emails:
            email.warnings = []
            for field, recommended in EMAIL_RECOMMENDED.items():
                if (length := len(getattr(email, field))) > recommended:
                    email.warnings.append(
                        f"{field.replace('_', ' ')} is {length} characters "
                        f"({recommended} recommended)"
                    )
        return self

    def digest(self) -> str:
        return f"{self.name}: " + "; ".join(
            f"day {e.send_day} '{clip(e.subject, 60)}'" for e in self.emails
        )

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {number} | {e.send_day} | {cell(e.purpose)} |"
            for number, e in enumerate(self.emails, 1)
        )
        overview = f"| Email | Day | Purpose |\n| --- | --- | --- |\n{rows}"
        letters = [
            "\n\n".join(
                [
                    f"### Email {number}: {cell(e.subject)}",
                    *([f"**Preview text:** {e.preview_text}"] if e.preview_text else []),
                    prose(e.body),
                    f"**Call to action:** {e.call_to_action}",
                    *([f"_Note: {'; '.join(e.warnings)}_"] if e.warnings else []),
                ]
            )
            for number, e in enumerate(self.emails, 1)
        ]
        return "\n\n".join([f"**{cell(self.name)}**", overview, *letters])
