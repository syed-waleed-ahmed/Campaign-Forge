"""Content agents of a campaign: core copy, ads, social calendar and email sequence."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar

from pydantic import BaseModel

from ...core.agent import AgentCategory, AgentOutput
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.refine import CHANGE_INPUT
from ...models import CampaignBrief
from ..brief_rules import SCHEDULED, SELLING
from ..channels import ASKED_CHANNELS, ad_channels, channel_note, social_channels
from ..schemas import (
    ADS_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    PLATFORM_LIMITS,
    SOCIAL_KIND,
    AdPack,
    CoreCopy,
    EmailSequence,
    SocialCalendar,
    calendar_weeks,
    last_send_day,
    platform_key,
)
from .common import (
    BRIEF,
    BRIEF_WITH_TONE,
    COPY,
    OPTIONAL_AUDIENCE,
    OPTIONAL_BRAND,
    OPTIONAL_POSITIONING,
    POSITIONING,
    StructuredAgent,
    brief_of,
    context,
    framed_brand,
    framed_brief,
    make_spec,
    named,
    product_rule,
    with_options,
)


def own_point(item: str) -> str:
    """Against the same text in every item: with few facts, a model puts all of them into each."""
    return (
        f"Each {item} makes one point of its own and leaves out the facts that this point does "
        "not need."
    )


def from_the_reader(item: str) -> str:
    """What an email is made of when the product has few facts: the day of its reader."""
    return (
        f"For each {item}, first take one given fact. Then look in the brief and the audience "
        "research for the moment in the reader's day where exactly this fact helps, and tell what "
        "happens there. A problem that no fact answers stays out: if nothing is given about "
        "noise, do not mention noise. A warranty is a promise to repair or replace, and no proof "
        f"that something lasts. Every {item} begins in its own way: with the fact, with a short "
        "statement or with a question, and never with 'When you'. Show the effect as a part of "
        "the scene, without 'That means'. Do not invent numbers or results of readers."
    )


def _limits_text(channels: list[str]) -> str:
    lines = []
    for channel in channels:
        key = platform_key(channel)
        if key is None:
            continue
        rules = ", ".join(
            f"{field} max {limit} characters{'' if kind == 'hard' else ' (recommended)'}"
            for field, (limit, kind) in PLATFORM_LIMITS[key].items()
        )
        lines.append(f"- {channel}: {rules}")
    return "Platform limits:\n" + "\n".join(lines) if lines else ""


def _asked(
    inputs: Mapping[str, Artifact], choose: Callable[[Sequence[str]], list[str]], what: str
) -> dict[str, Any]:
    """The channels of a writer as a rule for its answer, and a note about the others."""
    if CHANGE_INPUT in inputs:  # the text can have others, and the user can ask for one
        return {}
    channels = brief_of(inputs).channels
    chosen = choose(channels)
    note = channel_note(channels, chosen, what)
    asked = [named(channel) for channel in chosen]
    return {"validation_context": {ASKED_CHANNELS: asked}, "notes": [note] if note else []}


class CopywriterAgent(StructuredAgent):
    spec = make_spec(
        "copywriter",
        "Copywriter",
        "Campaign core copy: tagline, primary message, headlines, body copy and CTA.",
        category=AgentCategory.CONTENT,
        inputs=(
            with_options(BRIEF_WITH_TONE, *SELLING),
            POSITIONING,
            OPTIONAL_AUDIENCE,
            OPTIONAL_BRAND,
        ),
        output_kind=CORE_COPY_KIND,
        capabilities=("copywriting", "tagline", "headlines"),
        rubric=("on_brief", "clarity", "persuasiveness", "tone_match", "memorability"),
        max_tokens=800,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[CoreCopy]] = CoreCopy
    role = (
        "You are an award-winning copywriter. You write concise, specific, persuasive copy "
        "that sounds human and matches the requested tone."
    )
    shape = (
        '{"tagline": "...", "primary_message": "...", "headlines": ["...", "...", "..."], '
        '"body_copy": "...", "call_to_action": "..."}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        brief = brief_of(inputs)
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'positioning', 'audience')}\n\n"
            f"Task: write the campaign's core copy in a {named(brief.tone)} tone: a tagline, a 2-3 "
            "sentence primary message, 3-5 headlines, a body-copy paragraph, and a call to "
            f"action. Mention {named(brief.product_name)} by name. "
            f"{product_rule('the brief')}"
        )


class AdCopyAgent(StructuredAgent):
    spec = make_spec(
        "ad_copy",
        "Ad copy",
        "Platform-specific ad variants; character limits are checked by code.",
        category=AgentCategory.CONTENT,
        inputs=(with_options(BRIEF, *SELLING), COPY, OPTIONAL_POSITIONING, OPTIONAL_BRAND),
        output_kind=ADS_KIND,
        capabilities=("advertising", "paid_social", "search_ads"),
        rubric=("on_brief", "platform_fit", "persuasiveness", "tone_match"),
        max_tokens=1200,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[AdPack]] = AdPack
    role = (
        "You are a performance-marketing copywriter. You write ads that fit each platform's "
        "format and limits exactly."
    )
    shape = (
        '{"variants": [{"platform": "...", "headline": "...", "primary_text": "...", '
        '"description": "...", "call_to_action": "..."}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        channels = [named(c) for c in ad_channels(brief_of(inputs).channels)]
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'copy', 'positioning')}\n\n"
            f"{_limits_text(channels)}\n\n"
            "Task: write 2 ad variants for each of these channels and for no other: "
            f"{', '.join(channels)}. "
            "Keep the core message consistent but adapt the format to each platform. The two ads "
            f"for a channel make different points. {own_point('ad')} "
            f"{product_rule('the brief and the core copy')}"
        )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        return self.produce(inputs, ctx, **_asked(inputs, ad_channels, "ads"))

    def notes(self, value: Any) -> tuple[str, ...]:
        warnings = sum(len(v.warnings) for v in value.variants)
        return (f"{len(value.variants)} variants; {warnings} recommended-limit warning(s)",)


class SocialMediaAgent(StructuredAgent):
    spec = make_spec(
        "social_media",
        "Social media",
        "Platform-specific posts arranged as a content calendar (weeks computed by code).",
        category=AgentCategory.CONTENT,
        inputs=(with_options(BRIEF, *SCHEDULED), COPY, OPTIONAL_POSITIONING, OPTIONAL_BRAND),
        output_kind=SOCIAL_KIND,
        capabilities=("social_media", "content_calendar"),
        rubric=("on_brief", "platform_fit", "variety", "tone_match"),
        max_tokens=1500,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[SocialCalendar]] = SocialCalendar
    role = (
        "You are a social media manager. You plan varied, platform-native posts that build "
        "toward the campaign goal."
    )
    shape = (
        '{"weeks": 2, "posts": [{"platform": "...", "day": 1, "format": "post", '
        '"caption": "...", "hashtags": ["..."], "visual_idea": "..."}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        brief = brief_of(inputs)
        weeks = calendar_weeks(brief.duration_weeks)
        channels = [named(c) for c in social_channels(brief.channels)]
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'copy', 'positioning')}\n\n"
            f"Task: plan a {weeks}-week social calendar with 5-8 posts across these channels "
            f"and no other: {', '.join(channels)}. Use day numbers 1-{weeks * 7}, "
            "vary the formats (post, reel, story, carousel, thread), keep captions under 220 "
            "characters and X posts under 280, and use at most 4 hashtags per post. "
            f"{own_point('post')} "
            f"{product_rule('the brief and the core copy')}"
        )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        return self.produce(inputs, ctx, **_asked(inputs, social_channels, "posts"))

    def contract(self, given: Mapping[str, Any]) -> tuple[type[BaseModel], str]:
        weeks = calendar_weeks(given.get("duration_weeks"))
        return self.output_model, self.shape.replace('"weeks": 2', f'"weeks": {weeks}')

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)


class EmailMarketingAgent(StructuredAgent):
    spec = make_spec(
        "email_marketing",
        "Email marketing",
        "An email sequence with send-day offsets, subjects, preview text, body and CTA.",
        category=AgentCategory.CONTENT,
        inputs=(with_options(BRIEF_WITH_TONE, *SCHEDULED), COPY, OPTIONAL_AUDIENCE, OPTIONAL_BRAND),
        output_kind=EMAIL_KIND,
        capabilities=("email", "lifecycle", "nurture"),
        rubric=("on_brief", "sequence_logic", "persuasiveness", "tone_match"),
        max_tokens=1500,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[EmailSequence]] = EmailSequence
    role = (
        "You are a lifecycle email marketer. Each email in your sequences has one job and "
        "earns the next open."
    )
    shape = (
        '{"name": "...", "emails": [{"send_day": 0, "purpose": "...", "subject": "...", '
        '"preview_text": "...", "body": "...", "call_to_action": "..."}]}'
    )

    def rules(self, brief: CampaignBrief) -> str:
        if not brief.duration_weeks:
            return super().rules(brief)
        last = last_send_day(brief.duration_weeks)
        return f" Send every email by day {last}.{super().rules(brief)}"

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'copy', 'audience')}\n\n"
            "Task: write a 3-4 email sequence for this campaign. Give each email a send day "
            "(0 = launch), a single purpose, a subject under 60 characters, preview text "
            "under 90 characters, a body of 40 to 90 words, and a call to action. "
            f"{own_point('email')} No body repeats another one or the core copy. "
            f"{from_the_reader('body')} "
            f"{product_rule('the brief and the core copy')}"
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)
