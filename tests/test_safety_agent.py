"""The safety reviewer: rules matched by code, model flags only with a real quote."""

from __future__ import annotations

import json

import pytest

from campaign_forge.agents.library import SafetyReviewerAgent
from campaign_forge.agents.schemas import CORE_COPY_KIND, SafetyReview
from campaign_forge.exceptions import AgentError
from campaign_forge.providers import CompletionRequest

from .agent_helpers import artifact, run_context


def test_safety_review_keeps_only_model_flags_that_quote_the_content() -> None:
    copy = {
        "tagline": "The best bottle ever",
        "primary_message": "Clinically proven to keep you hydrated.",
        "headlines": ["Eco-friendly and bold", "For everyone", "Built to last"],
        "body_copy": "Only for young athletes. Risk-free trial.",
        "call_to_action": "Buy now",
    }

    def answer(request: CompletionRequest) -> str:
        return json.dumps(
            {
                "flags": [
                    {
                        "category": "targeting",
                        "deliverable": "copy",
                        "quote": "only for  young athletes",
                        "note": "excludes others",
                    },
                    {
                        "category": "health",
                        "deliverable": "copy",
                        "quote": "cures dehydration",
                        "note": "not in the copy",
                    },
                    {"category": "other", "deliverable": "ads", "quote": "Buy now", "note": "x"},
                ]
            }
        )

    ctx, _ = run_context(answer)
    output = SafetyReviewerAgent().run({"copy": artifact(CORE_COPY_KIND, copy)}, ctx)
    review = output.artifact.as_model(SafetyReview)
    by_source = {(f.source, f.category) for f in review.flags}
    assert {
        ("rule", "superlative"),
        ("rule", "health"),
        ("rule", "environmental"),
        ("rule", "finance"),
        ("model", "targeting"),
    } == by_source
    assert review.dropped_model_flags == 2 and not review.passed
    assert (
        "not legal advice" in review.to_markdown() and "2 model flag(s) dropped" in output.notes[1]
    )
    clean = SafetyReview(checked=["copy"], flags=[])
    assert clean.passed and "No risky claims" in clean.to_markdown()
    with pytest.raises(AgentError, match="at least one deliverable"):
        SafetyReviewerAgent().run({}, run_context()[0])
