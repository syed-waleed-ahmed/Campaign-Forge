"""What a caller may change in a plan before a run: skip optional steps, and spend less."""

from __future__ import annotations

import pytest

from campaign_forge.core.budget import BudgetLimits
from campaign_forge.exceptions import CampaignForgeError
from campaign_forge.orchestration import get_template
from campaign_forge.services import customize, tighten


def test_customize_skips_optional_steps_and_sets_limits() -> None:
    definition = get_template("full-campaign")
    limits = definition.limits.model_copy(update={"max_llm_calls": 12})
    custom = customize(definition, skip=["visuals", "social"], limits=limits)
    assert {s.id for s in custom.steps if not s.enabled} == {"visuals", "social"}
    assert custom.limits.max_llm_calls == 12
    assert customize(definition) == definition
    with pytest.raises(CampaignForgeError, match="Only optional steps"):
        customize(definition, skip=["copy"])
    assert isinstance(BudgetLimits.model_validate(custom.limits), BudgetLimits)


def test_tighten_lowers_a_limit_and_never_raises_one() -> None:
    limits = get_template("full-campaign").limits
    tight = tighten(limits, max_llm_calls=25, max_total_tokens=30_000, max_wall_seconds=1_200.0)
    assert (tight.max_llm_calls, tight.max_total_tokens, tight.max_wall_seconds) == (
        25,
        30_000,
        1_200.0,
    )
    small = get_template("performance-review").limits  # 15 calls, 40,000 tokens, 1,200 s
    kept = tighten(small, max_llm_calls=25, max_total_tokens=30_000, max_wall_seconds=3_600.0)
    assert (kept.max_llm_calls, kept.max_total_tokens, kept.max_wall_seconds) == (
        15,
        30_000,
        1_200.0,
    )
    assert tighten(small) == small
