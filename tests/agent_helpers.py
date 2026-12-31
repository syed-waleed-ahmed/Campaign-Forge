"""Shared helpers for agent tests: a brief, artifacts, sources and an offline run context."""

from __future__ import annotations

import json
from typing import Any

from campaign_forge.config import Settings
from campaign_forge.core import RunContext
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.domain.sources import SOURCES_KIND, SourceBundle, SourceDocument
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.models import CampaignBrief
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter

BRIEF = CampaignBrief(
    product_name="EcoSip Bottle",
    product_description="Insulated bottle that keeps drinks cold for 24 hours.",
    target_audience="hikers",
    goal="summer sales",
    tone="fresh",
    channels=["instagram", "email"],
)
#: The brief of docs/EXAMPLES.md: four channels, one of them with paid ads.
EXAMPLE_BRIEF = CampaignBrief(
    product_name="EcoSip Reusable Bottle",
    product_description=(
        "An insulated stainless-steel bottle that keeps drinks cold for 24 hours and hot for "
        "12. Leak-proof lid, lifetime warranty."
    ),
    target_audience="eco-conscious young professionals who hike at weekends",
    goal="drive summer sales",
    tone="fresh, energetic, practical",
    channels=["instagram", "tiktok", "email", "google ads"],
)
#: An advertising export with the columns the performance analyst reads.
PERFORMANCE_CSV = (
    "channel,impressions,clicks,conversions,spend,revenue\n"
    "Instagram,10000,250,10,$120.50,600\n"
    "Email,5000,400,30,0,1500\n"
)


def run_context(responder: Any = offline_responder) -> tuple[RunContext, FakeProvider]:
    """A run context whose only provider answers with ``responder``."""
    fake = FakeProvider(responder)
    settings = Settings(_env_file=None, provider="fake")  # type: ignore[call-arg]
    return RunContext.create(ProviderRouter(settings, providers={"fake": fake})), fake


def artifact(kind: str, value: Any) -> Artifact:
    """An artifact of ``kind`` from a model or, unvalidated, from a dict."""
    by = ProducedBy(agent_id="test")
    if isinstance(value, dict):
        return Artifact(kind=kind, data=value, produced_by=by)
    return Artifact.from_model(kind, value, produced_by=by)


def sources_of(*documents: tuple[str, str]) -> Artifact:
    """User documents, given as (name, content), as an artifact."""
    bundle = SourceBundle(documents=tuple(SourceDocument(name=n, content=c) for n, c in documents))
    return artifact(SOURCES_KIND, bundle)


def offline_answer(agent: str) -> dict[str, Any]:
    """The scripted answer of an agent, to change in a test before it is validated."""
    request = CompletionRequest.from_prompts("s", "Product name: EcoSip Bottle")
    request = request.model_copy(update={"metadata": {"agent": agent}})
    return json.loads(offline_responder(request))  # type: ignore[no-any-return]
