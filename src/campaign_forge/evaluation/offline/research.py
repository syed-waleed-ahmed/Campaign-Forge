"""Offline answers of the research agents, with citations when the prompt has evidence."""

from __future__ import annotations

import json
import re

from ...providers.base import CompletionRequest
from .request import Responder, channels_of, evidence_ids_of, product_of, prompt_of
from .search import OFFLINE_COMPETITOR

#: A source of the user as the research reads it: its id, its name and its first line.
_USER_SOURCE_RE = re.compile(r"^\[(ev-[0-9a-f]{12})\] \(user source\) (.+)\n(.+)$", re.MULTILINE)
_MAX_QUOTED_SOURCES = 3
_QUOTE_CHARS = 100


def _cited(request: CompletionRequest, text: str) -> dict[str, object]:
    """A finding that cites the first search result in the prompt, if any."""
    given = {found[0] for found in _USER_SOURCE_RE.findall(prompt_of(request))}
    ids = [evidence_id for evidence_id in evidence_ids_of(request) if evidence_id not in given]
    if ids:
        return {"statement": text, "basis": "external_source", "evidence_ids": ids[:1]}
    return {"statement": text, "basis": "model_assumption"}


def _researched(request: CompletionRequest, text: str) -> list[dict[str, object]]:
    """What the user's sources say, or else :func:`_cited`.

    A model would draw something from a source. This only repeats how it begins, which is true
    whatever it says, and shows where the finding comes from.
    """
    quoted: list[dict[str, object]] = []
    for evidence_id, name, line in _USER_SOURCE_RE.findall(prompt_of(request)):
        title = name.partition(" - user:")[0] if " - user:" in name else name.rpartition(" - ")[0]
        start = line.strip()
        if len(start) > _QUOTE_CHARS:
            start = f"{start[:_QUOTE_CHARS].rstrip()}..."
        quoted.append(
            {
                "statement": f'Your source "{title}" begins: "{start}"',
                "basis": "user_provided",
                "evidence_ids": [evidence_id],
            }
        )
    return quoted[:_MAX_QUOTED_SOURCES] or [_cited(request, text)]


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
                *_researched(request, "Buyers in this category value durability and convenience."),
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
                *_researched(
                    request, "Shoppers in this category value durability and convenience."
                ),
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
