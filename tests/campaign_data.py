"""A campaign with ads, posts and emails, saved without a run."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from campaign_forge.agents.schemas import (
    ADS_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    SOCIAL_KIND,
    AdPack,
    CoreCopy,
    EmailSequence,
    SocialCalendar,
)
from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, ProducedBy, Scope
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.services import Platform
from campaign_forge.services.connectors import Clients
from campaign_forge.storage import Output
from campaign_forge.tools.google_analytics import GoogleAnalytics

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
BRIEF = BriefDraft(product_name="EcoSip", channels=["Facebook", "email"])

COPY = CoreCopy(
    tagline="Cold all day",
    primary_message="A bottle that keeps water cold.",
    headlines=["Cold", "Colder", "Coldest"],
    body_copy="A bottle.",
    call_to_action="Buy",
)
ADS = {
    "variants": [
        {
            "platform": "Facebook",
            "headline": "Cold for 24 hours",
            "primary_text": 'Ice, still there at "night"; yes, really.',
            "call_to_action": "Shop now",
        },
        {
            "platform": "Google Search",
            "headline": "Cold water all day",
            "primary_text": "Steel bottle.",
            "description": "Free returns.",
            "call_to_action": "See it",
        },
    ]
}
SOCIAL = {
    "weeks": 2,
    "posts": [
        {
            "platform": "Instagram",
            "day": day,
            "format": "reel",
            "caption": caption,
            "hashtags": ["#coldwater"],
            "visual_idea": "The bottle in the sun",
        }
        for day, caption in ((1, "First day"), (4, "Fourth day"), (11, "Last day"))
    ],
}
EMAILS = {
    "name": "Welcome",
    "emails": [
        {
            "send_day": day,
            "purpose": "Introduce",
            "subject": f"Letter {number}",
            "preview_text": "A quick note",
            "body": f"Hello.\n\nThis is letter {number}.",
            "call_to_action": "Take a look",
        }
        for number, day in ((1, 0), (2, 3), (3, 40))
    ],
}


def platform(
    tmp_path: Path,
    *,
    google_analytics: GoogleAnalytics | None = None,
    clients: Clients | None = None,
    **settings: Any,
) -> Platform:
    return Platform(
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
            **settings,
        ),
        google_analytics=google_analytics,
        clients=clients,
    )


def text(kind: str, model: BaseModel, provider: str = "gemini") -> Artifact:
    by = ProducedBy(agent_id="test", provider=provider, model="gemini-2.5-flash")
    return Artifact.from_model(kind, model, produced_by=by)


def campaign(
    platform: Platform,
    *,
    scope: Scope = ME,
    name: str = "Summer sale",
    ads: dict[str, Any] | None = None,
    social: dict[str, Any] | None = None,
    emails: dict[str, Any] | None = None,
    provider: str = "gemini",
    ready: Sequence[str] = (),
) -> str:
    """The id of a campaign whose texts look as if a model had just written them.

    ``ready``: the names of the texts that somebody saw before the run was over, one by one.
    """
    store = platform.campaigns._store
    created = store.create(scope, name=name, workflow="full-campaign", brief=BRIEF)
    run = store.link_run(
        scope, created.id, f"run-{uuid.uuid4().hex[:8]}", revision=1, status="starting"
    )
    outputs = [
        Output("copy", text(CORE_COPY_KIND, COPY, provider)),
        Output("ads", text(ADS_KIND, AdPack.model_validate(ads or ADS), provider)),
        Output(
            "social", text(SOCIAL_KIND, SocialCalendar.model_validate(social or SOCIAL), provider)
        ),
        Output("email", text(EMAIL_KIND, EmailSequence.model_validate(emails or EMAILS), provider)),
    ]
    for name in ready:
        seen = [output for output in outputs if output.name == name]
        store.adopt(scope, run, seen, status="running", settled=False)
    store.adopt(scope, run, outputs, status="completed", settled=True)
    return created.id


def item_id(platform: Platform, campaign_id: str, name: str, scope: Scope = ME) -> str:
    view = platform.campaigns.view(scope, campaign_id)
    return next(c.item.id for c in view.content if c.item.name == name)


def edit(platform: Platform, campaign_id: str, name: str, data: dict[str, Any]) -> None:
    content_id = item_id(platform, campaign_id, name)
    base = platform.campaigns.content(ME, campaign_id, content_id).newest
    platform.campaigns.edit(ME, campaign_id, content_id, base=base, data=data)
