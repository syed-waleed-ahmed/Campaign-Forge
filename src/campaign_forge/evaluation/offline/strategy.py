"""Offline answers of the strategy agents and of the workflow planner."""

from __future__ import annotations

import json

from ...providers.base import CompletionRequest
from .options import duration_of, option_of
from .pages import site_of
from .request import Responder, channels_of, product_of


def _positioning(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "positioning_statement": f"For busy people who value reliability, {product} is the "
            "everyday essential that just works, unlike disposable alternatives.",
            "value_propositions": ["Lasts for years", "Simple to use every day"],
            "messaging_pillars": [
                {"name": "Reliability", "message": "Built to last.", "proof_points_needed": []},
                {"name": "Ease", "message": "Fits any routine.", "proof_points_needed": []},
            ],
            "benefit_ladder": [
                {
                    "feature": "Durable build",
                    "benefit": "Fewer replacements",
                    "emotional_payoff": "Peace of mind",
                }
            ],
            "differentiators": ["Designed for daily use"],
        }
    )


def _plan(request: CompletionRequest) -> str:
    channels = channels_of(request)
    weeks = duration_of(request) or 4
    launch = (weeks + 1) // 2
    phases = [
        {"name": "Launch", "weeks": launch, "focus": "Awareness", "activities": ["Announce"]},
        {
            "name": "Sustain",
            "weeks": weeks - launch,
            "focus": "Conversion",
            "activities": ["Retarget"],
        },
    ]
    money = {"budget_weight": 5} if option_of(request, "budget") else {}
    return json.dumps(
        {
            "objectives": [f"Grow awareness of {product_of(request)}"],
            "kpis": ["reach", "conversion rate"],
            "channels": [
                {
                    "channel": c,
                    "role": "Drive awareness and action",
                    "weight": 5,
                    **money,
                    "kpis": ["clicks"],
                }
                for c in channels
            ],
            "phases": [phase for phase in phases if phase["weeks"]],
        }
    )


def _funnel(request: CompletionRequest) -> str:
    product = product_of(request)
    stages = [
        ("Awareness", "Reach people who have the problem", "Reach"),
        ("Consideration", f"Show why {product} fits their routine", "Engaged visitors"),
        ("Conversion", "Turn interest into a first purchase", "Conversion rate"),
    ]
    return json.dumps(
        {
            "stages": [
                {
                    "name": name,
                    "goal": goal,
                    "content": [f"{name} post about {product}", f"{name} short video"],
                    "conversion_point": f"{name} click-through",
                    "metric": metric,
                }
                for name, goal, metric in stages
            ],
            "lead_magnets": [
                {
                    "title": f"The {product} care guide",
                    "format": "PDF checklist",
                    "promise": "Keep your gear in shape for years.",
                    "stage": "Consideration",
                }
            ],
        }
    )


def _growth(request: CompletionRequest) -> str:
    product = product_of(request)
    ideas = [
        ("Referral credit", "email", 7, 6, 6),
        ("Creator unboxing series", "tiktok", 8, 5, 5),
        ("Bundle with a cleaning kit", "website", 6, 7, 8),
        ("Retargeting with reviews", "meta", 6, 6, 7),
        ("Trail-club partnership", "partnerships", 7, 4, 5),
    ]
    return json.dumps(
        {
            "ideas": [
                {
                    "name": name,
                    "hypothesis": f"{name} will grow {product} sales among the target audience.",
                    "channel": channel,
                    "impact": impact,
                    "confidence": confidence,
                    "ease": ease,
                }
                for name, channel, impact, confidence, ease in ideas
            ]
        }
    )


def _brand(request: CompletionRequest) -> str:
    product = site_of(request) or product_of(request)
    return json.dumps(
        {
            "name": product,
            "voice": f"{product} speaks plainly and warmly, like a friend who knows the product.",
            "tone_words": ["warm", "plain", "confident"],
            "audience": "People who want things that simply work.",
            "values": ["durability", "honesty"],
            "guidelines": ["Lead with a concrete benefit", "Use short sentences"],
            "avoid": ["Hype", "Claims the brief cannot support"],
            "preferred_terms": ["every day", "for years"],
            "banned_terms": ["revolutionary", "game-changing", "cheap"],
            "visual_style": "Natural light, real people, uncluttered backgrounds.",
        }
    )


def _choose_template(request: CompletionRequest) -> str:
    return json.dumps({"template": "full-campaign", "rationale": "Default plan."})


RESPONDERS: dict[str, Responder] = {
    "positioning": _positioning,
    "marketing_strategist": _plan,
    "funnel_strategist": _funnel,
    "growth_strategist": _growth,
    "brand_strategist": _brand,
    "planner": _choose_template,
}
