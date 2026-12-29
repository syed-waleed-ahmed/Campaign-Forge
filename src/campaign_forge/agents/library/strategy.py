"""Strategy agents: positioning, the marketing plan, the funnel and growth ideas.

The model proposes and rates; code computes effort shares, ICE scores and ranks (ADR-011).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from ...core.agent import AgentCategory, InputSpec
from ...domain.artifacts import Artifact
from ..schemas import (
    FUNNEL_KIND,
    GROWTH_KIND,
    MARKET_KIND,
    PERFORMANCE_KIND,
    PLAN_KIND,
    POSITIONING_KIND,
    FunnelPlan,
    GrowthBacklog,
    MarketingPlan,
    Positioning,
)
from .common import (
    AUDIENCE,
    BRIEF_WITH_CHANNELS,
    BRIEF_WITHOUT_STYLE,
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
)

_MARKET = InputSpec(name="market", kind=MARKET_KIND, required=False)
_PLAN = InputSpec(name="plan", kind=PLAN_KIND, required=False)
_PERFORMANCE = InputSpec(name="performance", kind=PERFORMANCE_KIND, required=False)


class PositioningAgent(StructuredAgent):
    spec = make_spec(
        "positioning",
        "Positioning",
        "Positioning statement, value propositions, messaging pillars and benefit ladder.",
        category=AgentCategory.STRATEGY,
        inputs=(BRIEF_WITHOUT_STYLE, AUDIENCE, _MARKET),
        output_kind=POSITIONING_KIND,
        capabilities=("positioning", "messaging", "value_proposition"),
        rubric=("distinctiveness", "on_brief", "clarity"),
        max_tokens=900,
        prompt_version="2",
    )
    output_model: ClassVar[type[Positioning]] = Positioning
    role = (
        "You are a brand positioning strategist. You turn product facts and audience needs "
        "into one sharp, defensible position."
    )
    shape = (
        '{"positioning_statement": "For [audience] who [need], [product] is the [category] '
        'that [benefit], unlike [alternative].", "value_propositions": ["...", "..."], '
        '"messaging_pillars": [{"name": "...", "message": "...", "proof_points_needed": ["..."]}], '
        '"benefit_ladder": [{"feature": "...", "benefit": "...", "emotional_payoff": "..."}], '
        '"differentiators": ["..."]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{context(inputs, 'audience', 'market')}\n\n"
            "Task: write the positioning statement, 2-4 value propositions, 2-4 messaging "
            "pillars (with the proof points we would need to back each claim), a benefit "
            "ladder from product features, and 1-3 differentiators. Do not invent product "
            "features beyond the brief."
        )


class MarketingStrategistAgent(StructuredAgent):
    spec = make_spec(
        "marketing_strategist",
        "Marketing strategist",
        "Objectives, KPIs, channel mix and phases; effort shares are computed by code.",
        category=AgentCategory.STRATEGY,
        inputs=(BRIEF_WITH_CHANNELS, POSITIONING, OPTIONAL_AUDIENCE),
        output_kind=PLAN_KIND,
        capabilities=("strategy", "channel_mix", "kpis", "timeline"),
        rubric=("feasibility", "on_brief", "measurability"),
        max_tokens=1000,
        prompt_version="2",
    )
    output_model: ClassVar[type[MarketingPlan]] = MarketingPlan
    role = (
        "You are a pragmatic marketing strategist. You plan campaigns that a small team "
        "can execute and measure."
    )
    shape = (
        '{"objectives": ["..."], "kpis": ["..."], "channels": [{"channel": "...", "role": "...", '
        '"weight": 5, "kpis": ["..."]}], "phases": [{"name": "...", "weeks": 2, "focus": "...", '
        '"activities": ["..."]}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        channels = ", ".join(brief_of(inputs).channels)
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{context(inputs, 'positioning', 'audience')}\n\n"
            f"Task: plan the campaign. Use these channels: {channels} (each once). For each "
            "channel give its role, a relative effort weight from 1 to 10, and 1-3 KPIs. "
            "Add 1-3 measurable objectives and 2-4 phases with durations in weeks. Do not "
            "compute percentages; weights are enough."
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        shares = ", ".join(f"{c.channel} {c.share_percent}%" for c in value.channels)
        return (f"effort shares computed from weights: {shares}",)


class FunnelStrategistAgent(StructuredAgent):
    spec = make_spec(
        "funnel_strategist",
        "Funnel strategist",
        "Funnel stages with content, conversion points and metrics, plus lead-magnet concepts.",
        category=AgentCategory.STRATEGY,
        inputs=(BRIEF_WITH_CHANNELS, OPTIONAL_POSITIONING, OPTIONAL_AUDIENCE, OPTIONAL_BRAND),
        output_kind=FUNNEL_KIND,
        capabilities=("funnel_design", "lead_magnets", "conversion_paths"),
        rubric=("on_brief", "completeness", "actionability"),
        max_tokens=1000,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[FunnelPlan]] = FunnelPlan
    role = (
        "You are a demand-generation strategist. You design funnels where every stage has a "
        "clear job, a conversion point and a metric."
    )
    shape = (
        '{"stages": [{"name": "Awareness", "goal": "...", "content": ["..."], '
        '"conversion_point": "...", "metric": "..."}], "lead_magnets": [{"title": "...", '
        '"format": "...", "promise": "...", "stage": "Awareness"}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n{framed_brand(inputs)}"
            f"{context(inputs, 'positioning', 'audience')}\n\n"
            "Task: design a 3-5 stage funnel for this campaign. For each stage give its goal, "
            "1-4 content pieces, one conversion point and one metric. Then propose 1-3 lead "
            "magnets, each naming the stage it serves (use the stage names exactly)."
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)


class GrowthStrategistAgent(StructuredAgent):
    spec = make_spec(
        "growth_strategist",
        "Growth strategist",
        "A backlog of growth experiments; the model rates impact, confidence and ease, and "
        "code computes ICE scores and the ranking.",
        category=AgentCategory.STRATEGY,
        inputs=(BRIEF_WITH_CHANNELS, _PLAN, _PERFORMANCE),
        output_kind=GROWTH_KIND,
        capabilities=("growth_strategy", "experiment_backlog", "ice_scoring"),
        rubric=("on_brief", "actionability", "variety"),
        max_tokens=1000,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[GrowthBacklog]] = GrowthBacklog
    role = (
        "You are a growth lead. You propose specific, testable growth ideas and rate them "
        "honestly; you never pad the list with generic advice."
    )
    shape = (
        '{"ideas": [{"name": "...", "hypothesis": "...", "channel": "...", "impact": 7, '
        '"confidence": 5, "ease": 6}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{context(inputs, 'plan', 'performance')}\n\n"
            "Task: propose 5-8 growth experiments for this product. Give each a name, a "
            "one-sentence hypothesis, a channel, and integer ratings from 1 to 10 for impact, "
            "confidence and ease. Do not compute scores or rank them; that is done for you."
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)
