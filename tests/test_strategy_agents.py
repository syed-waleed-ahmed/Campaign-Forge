"""Growth ideas and funnels: rules of their contracts, and ranking done by code."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from campaign_forge.agents.schemas import FunnelPlan, GrowthBacklog

from .agent_helpers import offline_answer


def test_growth_ice_is_computed_and_ranked_by_code() -> None:
    backlog = GrowthBacklog.model_validate(
        {
            "ideas": [
                {
                    "name": "B",
                    "hypothesis": "h",
                    "channel": "c",
                    "impact": 4,
                    "confidence": 4,
                    "ease": 4,
                    "ice": 9.9,
                },
                {
                    "name": "A",
                    "hypothesis": "h",
                    "channel": "c",
                    "impact": 9,
                    "confidence": 6,
                    "ease": 6,
                },
                {
                    "name": "C",
                    "hypothesis": "h",
                    "channel": "c",
                    "impact": 7,
                    "confidence": 7,
                    "ease": 7,
                },
            ]
        }
    )
    assert [(i.name, i.ice) for i in backlog.ideas] == [("A", 7.0), ("C", 7.0), ("B", 4.0)]
    assert "| 1 | A |" in backlog.to_markdown()


def test_funnel_lead_magnets_must_name_real_stages() -> None:
    plan = offline_answer("funnel_strategist")
    assert FunnelPlan.model_validate(plan).digest().startswith("Funnel: Awareness")
    plan["lead_magnets"][0]["stage"] = "Nowhere"
    with pytest.raises(ValidationError, match="not one of the funnel's stages"):
        FunnelPlan.model_validate(plan)
