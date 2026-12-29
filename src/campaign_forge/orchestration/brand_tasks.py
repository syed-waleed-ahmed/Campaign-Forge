"""Two short workflows around a brand that are not campaigns of their own (ADR-055).

They run like every other workflow, so their calls are counted, budgeted and kept with the
run. They are not offered as campaign types, and the campaign history leaves them out.
"""

from __future__ import annotations

from ..agents.library.brand import CHECKED_KINDS
from ..core.budget import BudgetLimits
from ..domain.brand import BRAND_KIND
from ..domain.sources import SOURCES_KIND
from .definition import StepDefinition, WorkflowDefinition

BRAND_CHECK_ID, BRAND_DRAFT_ID = "campaign-brand-check", "brand-from-website"
#: One call, and a second one if the first answer cannot be used.
_LIMITS = BudgetLimits(max_llm_calls=3, max_total_tokens=20_000, max_wall_seconds=300)


def brand_check() -> WorkflowDefinition:
    """The brand check of finished texts, as a run of its own."""
    return WorkflowDefinition(
        id=BRAND_CHECK_ID,
        name="Brand check",
        description="Checks the newest texts of a campaign against its brand.",
        inputs={"brand": BRAND_KIND},
        optional_inputs=dict(CHECKED_KINDS),
        steps=(
            StepDefinition(
                id="check",
                agent="brand_consistency",
                inputs={name: f"input:{name}" for name in ("brand", *CHECKED_KINDS)},
            ),
        ),
        outputs={"brand_check": "step:check"},
        limits=_LIMITS,
    )


def brand_draft() -> WorkflowDefinition:
    """A brand profile suggested from the text of a website."""
    return WorkflowDefinition(
        id=BRAND_DRAFT_ID,
        name="Brand draft from a website",
        description="Suggests a brand profile from a page. A person edits and saves it.",
        inputs={"sources": SOURCES_KIND},
        steps=(
            StepDefinition(
                id="brand", agent="brand_strategist", inputs={"sources": "input:sources"}
            ),
        ),
        outputs={"brand": "step:brand"},
        limits=_LIMITS,
    )
