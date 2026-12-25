"""Offline answers of the analytics agents."""

from __future__ import annotations

import json

from ...providers.base import CompletionRequest
from .request import Responder, product_of


def _experiments(request: CompletionRequest) -> str:
    product = product_of(request)
    return json.dumps(
        {
            "experiments": [
                {
                    "name": "Benefit-led headline",
                    "hypothesis": f"Leading with durability lifts {product} conversions.",
                    "control": "Current headline",
                    "variant": "Durability-first headline",
                    "primary_metric": "conversion rate",
                    "baseline_rate": 0.03,
                    "minimum_detectable_effect": 0.2,
                },
                {
                    "name": "Lifestyle ad image",
                    "hypothesis": "Real-use imagery earns more clicks than studio shots.",
                    "control": "Studio product shot",
                    "variant": "Outdoor lifestyle shot",
                    "primary_metric": "click-through rate",
                    "baseline_rate": 0.02,
                    "minimum_detectable_effect": 0.15,
                },
            ]
        }
    )


def _performance(request: CompletionRequest) -> str:
    return json.dumps(
        {
            "summary": "Spend is concentrated where conversion costs are highest; the table "
            "above shows where each dollar works hardest.",
            "insights": [
                "The channel with the highest CTR is not the one with the lowest CPA.",
                "Revenue per dollar differs sharply between channels.",
            ],
            "recommendations": [
                "Shift budget toward the channel with the best ROAS in the table.",
                "Test a new creative where CTR is lowest before cutting spend.",
            ],
        }
    )


def _cro(request: CompletionRequest) -> str:
    return json.dumps(
        {
            "recommendations": [
                {
                    "change": "Replace the proof placeholders with real customer quotes.",
                    "reason": "Specific proof reduces doubt at the decision point.",
                    "impact": "high",
                },
                {
                    "change": "Make the button say exactly what happens next.",
                    "reason": "A specific call to action sets expectations.",
                    "impact": "medium",
                },
            ]
        }
    )


RESPONDERS: dict[str, Responder] = {
    "experiment_designer": _experiments,
    "performance_analyst": _performance,
    "cro_advisor": _cro,
}
