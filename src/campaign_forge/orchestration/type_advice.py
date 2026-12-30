"""The question which type of campaign fits a brief, as a workflow of one step.

Like the work on a brand (``brand_tasks.py``) it is a run, so its call is counted, budgeted and
kept with the run. It is not offered as a campaign type, and the campaign history leaves it out.
"""

from __future__ import annotations

from ..agents.schemas import BRIEF_KIND
from ..agents.schemas.planning import WORKFLOW_OPTIONS_INPUT, WORKFLOW_OPTIONS_KIND
from ..core.budget import BudgetLimits
from .definition import StepDefinition, WorkflowDefinition

TYPE_ADVICE_ID = "campaign-type-advice"


def type_advice() -> WorkflowDefinition:
    return WorkflowDefinition(
        id=TYPE_ADVICE_ID,
        name="Suggest a campaign type",
        description="Suggests a type of campaign for a brief. A person decides.",
        inputs={"brief": BRIEF_KIND, WORKFLOW_OPTIONS_INPUT: WORKFLOW_OPTIONS_KIND},
        steps=(
            StepDefinition(
                id="choice",
                agent="planner",
                inputs={
                    "brief": "input:brief",
                    WORKFLOW_OPTIONS_INPUT: f"input:{WORKFLOW_OPTIONS_INPUT}",
                },
            ),
        ),
        outputs={"proposal": "step:choice"},
        # One call. One more if the answer cannot be read, and one if it was cut off.
        limits=BudgetLimits(max_llm_calls=3, max_total_tokens=15_000, max_wall_seconds=300),
    )
