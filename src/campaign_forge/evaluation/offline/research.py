"""Offline answers of the research agents, with citations when the prompt has evidence."""

from __future__ import annotations

import json

from ...providers.base import CompletionRequest
from .request import Responder, channels_of, evidence_ids_of, product_of, prompt_of
from .search import OFFLINE_COMPETITOR


def _cited(request: CompletionRequest, text: str) -> dict[str, object]:
    """A finding that cites the first evidence id in the prompt, if any."""
    ids = evidence_ids_of(request)
    if ids:
        return {"statement": text, "basis": "external_source", "evidence_ids": ids[:1]}
    return {"statement": text, "basis": "model_assumption"}


def _finding(text: str, basis: str = "model_assumption") -> dict[str, str]:
    return {"statement": text, "basis": basis}


def _audience(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "summary": f"Busy buyers who want {product} to make a daily routine simpler.",
            "personas": [
                {
                    "name": "Practical planner",
                    "description": f"Researches before buying and expects {product} to last.",
                    "motivations": ["save time", "buy once, buy well"],
                    "pain_points": ["unreliable products", "too much choice"],
                    "objections": ["price"],
                    "preferred_channels": channels_of(request)[:2],
                }
            ],
            "insights": [
                _finding(f"The brief positions {product} for this audience.", "user_provided"),
                _cited(request, "Buyers in this category value durability and convenience."),
                _finding("Buyers in this category respond to proof of durability."),
            ],
        }
    )


def _market(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "category_summary": f"{product} competes in a crowded, quality-led category.",
            "trends": [
                _cited(request, "Shoppers in this category value durability and convenience."),
                _finding("Shoppers increasingly favour products that last longer."),
            ],
            "competitor_angles": [_finding("Competitors tend to lead with price promotions.")],
            "positioning_angles": ["durability", "everyday convenience", "honest value"],
        }
    )


def _competitors(request: CompletionRequest) -> str:
    competitors = []
    # Name a competitor only if it appears in the material (the agent's own guard enforces it).
    if evidence_ids_of(request) and OFFLINE_COMPETITOR in prompt_of(request):
        competitors.append(
            {
                "name": OFFLINE_COMPETITOR,
                "summary": f"{OFFLINE_COMPETITOR} is an established alternative.",
                "positioning": _cited(request, f"{OFFLINE_COMPETITOR} competes mainly on price."),
                "strengths": [_cited(request, "Well-known in the category.")],
                "weaknesses": [_finding("Less focus on durability.")],
            }
        )
    return json.dumps(
        {
            "competitors": competitors,
            "opportunities": [
                _finding(f"Lead on durability against {product_of(request)}'s rivals.")
            ],
        }
    )


def _plan_or(builder: Responder) -> Responder:
    """Answer a research plan request with a query; otherwise use ``builder``."""

    def respond(request: CompletionRequest) -> str:
        if request.metadata.get("phase") == "plan":
            return json.dumps({"queries": [f"{product_of(request)} market"]})
        return builder(request)

    return respond


RESPONDERS: dict[str, Responder] = {
    "audience_research": _plan_or(_audience),
    "market_research": _plan_or(_market),
    "competitor_research": _plan_or(_competitors),
}
