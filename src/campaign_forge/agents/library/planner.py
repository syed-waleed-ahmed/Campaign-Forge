"""The planner: which workflow fits a brief, and which optional steps it does not need.

It can only choose from the workflows that it is given (ADR-002), and it reads them from its
input: the templates belong to a layer above this one.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

from ...core.agent import AgentCategory, AgentOutput, AgentSpec, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...providers.base import CompletionRequest
from ...security.untrusted import with_untrusted_policy
from ..schemas.planning import (
    WORKFLOW_OPTIONS_INPUT,
    WORKFLOW_OPTIONS_KIND,
    WORKFLOW_PROPOSAL_KIND,
    PlanProposal,
    WorkflowOption,
    WorkflowOptions,
)
from .common import (
    BRIEF_WITH_CHANNELS,
    JSON_ONLY,
    agent_output,
    framed_brief,
    make_spec,
    with_options,
)

_TASK = """\
Choose the one template whose texts serve the goal of the brief, for its audience and in its \
channels.
- If several fit, take the one that writes the least beyond what the brief asks for. Every step \
costs time and quota.
- "disabled_steps" are the optional steps of that template that this brief does not need, such \
as a step for a channel that the brief does not name. Use only the names in its list. An empty \
list is normal.
- "rationale" is for the person who wrote the brief: one or two short sentences in English, at \
most 40 words. Say what in the brief led to the choice. Promise no result.

Return ONLY a JSON object of this shape:
{"template": "...", "disabled_steps": [], "rationale": "..."}"""


class PlannerAgent:
    spec: ClassVar[AgentSpec] = make_spec(
        "planner",
        "Planner",
        "Chooses the workflow that fits a brief, and the optional steps that it does not need.",
        category=AgentCategory.STRATEGY,
        inputs=(
            with_options(BRIEF_WITH_CHANNELS, "objective"),
            InputSpec(name=WORKFLOW_OPTIONS_INPUT, kind=WORKFLOW_OPTIONS_KIND),
        ),
        output_kind=WORKFLOW_PROPOSAL_KIND,
        capabilities=("planning",),
        rubric=(
            "Is the workflow one of those given?",
            "Does it write for the channels and the goal of the brief, and little else?",
            "Does the reason name something that is in the brief?",
        ),
        max_tokens=300,
        max_calls=3,
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        options = inputs[WORKFLOW_OPTIONS_INPUT].as_model(WorkflowOptions)
        listed = "\n".join(_line(workflow) for workflow in options.workflows)
        request = CompletionRequest.from_prompts(
            with_untrusted_policy(
                f"You plan what is written for one marketing campaign. {JSON_ONLY}"
            ),
            f"Campaign brief:\n{framed_brief(inputs)}\n\nTemplates:\n{listed}\n\n{_TASK}",
        )
        result = ctx.complete_structured(self.spec, request, PlanProposal)
        return agent_output(self.spec, result.value, result.responses)


def _line(workflow: WorkflowOption) -> str:
    steps = ", ".join(workflow.optional_steps)
    ending = f" Optional steps: {steps}." if steps else ""
    return f"- {workflow.id} ({workflow.name}): {workflow.description}{ending}"
