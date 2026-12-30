"""What the planner chooses from, and what it may propose (ADR-002)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

WORKFLOW_OPTIONS_INPUT = "options"
WORKFLOW_OPTIONS_KIND = "input.workflow_options@1"
WORKFLOW_PROPOSAL_KIND = "plan.workflow@1"


class WorkflowOption(BaseModel):
    """A workflow that the planner can choose."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str
    #: The steps that can be left out. One that the workflow itself decides about is not here.
    optional_steps: tuple[str, ...] = ()


class WorkflowOptions(BaseModel):
    model_config = ConfigDict(frozen=True)

    workflows: tuple[WorkflowOption, ...] = ()


class PlanProposal(BaseModel):
    """What the planner may propose. Code checks every name in it."""

    model_config = ConfigDict(extra="ignore")

    template: str = Field(min_length=1, max_length=60)
    disabled_steps: list[str] = Field(default_factory=list, max_length=50)
    rationale: str = Field(default="", max_length=1000)
