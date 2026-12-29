"""Revision cases of the Evaluation Lab: one text, one instruction, and what must change.

A case has the version to improve and the instruction. One agent runs with both, as in a
campaign, and code looks for the words that show whether the instruction was followed and
whether the rest of the text survived.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..agents.fields import content_text
from ..core.registry import AgentRegistry
from ..domain.artifacts import Artifact, ProducedBy
from ..domain.review import PREVIOUS_DRAFT_INPUT, REVIEW_FEEDBACK_INPUT, ReviewResult
from ..orchestration.definition import StepDefinition, WorkflowDefinition

REVISION_DATASET = "revision"
STEP = "text"


class Revision(BaseModel):
    """What a revision case adds to its brief, sources and brand."""

    model_config = ConfigDict(extra="forbid")

    agent: str
    #: The version to improve, as data of the agent's output contract.
    draft: dict[str, Any]
    instructions: str = Field(min_length=1)
    #: What the agent needs besides the brief, by input name.
    inputs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    #: Words of the new version: from the instruction, and from what has to stay.
    must_have: list[str] = Field(default_factory=list)
    #: Words of the draft that have to go.
    must_not_have: list[str] = Field(default_factory=list)


def revision_workflow(revision: Revision, registry: AgentRegistry) -> WorkflowDefinition:
    """One step: the agent with every input that the case or its brief can give."""
    kinds = {item.name: item.kind for item in registry.spec(revision.agent).inputs}
    given = {"brief", REVIEW_FEEDBACK_INPUT, PREVIOUS_DRAFT_INPUT, *revision.inputs}
    optional = {"sources", "brand"} & set(kinds)
    return WorkflowDefinition(
        id="revision",
        name="Revision of one text",
        inputs={name: kinds[name] for name in kinds if name in given},
        optional_inputs={name: kinds[name] for name in sorted(optional)},
        steps=(
            StepDefinition(
                id=STEP,
                agent=revision.agent,
                inputs={name: f"input:{name}" for name in kinds if name in given | optional},
            ),
        ),
        outputs={STEP: f"step:{STEP}"},
    )


def revision_inputs(revision: Revision, registry: AgentRegistry) -> dict[str, Artifact]:
    """The draft, the instruction as a review, and the other texts that the case gives."""
    spec = registry.spec(revision.agent)
    kinds = {item.name: item.kind for item in spec.inputs}
    by = ProducedBy(agent_id="lab")
    review = ReviewResult(
        score=0.5, summary="A person asked for a change.", instructions=revision.instructions
    )
    return {
        REVIEW_FEEDBACK_INPUT: Artifact.from_model(
            kinds[REVIEW_FEEDBACK_INPUT], review, produced_by=by
        ),
        PREVIOUS_DRAFT_INPUT: Artifact(kind=spec.output_kind, data=revision.draft, produced_by=by),
        **{
            name: Artifact(kind=kinds[name], data=data, produced_by=by)
            for name, data in revision.inputs.items()
        },
    }


def revision_problems(revision: Revision, artifact: Artifact) -> tuple[str, str]:
    """What the new version lacks, and what it kept although it had to go ("" for nothing)."""
    text = " ".join(content_text(artifact.data).casefold().split())
    lacks = [word for word in revision.must_have if word.casefold() not in text]
    kept = [word for word in revision.must_not_have if word.casefold() in text]
    return ", ".join(map(repr, lacks)), ", ".join(map(repr, kept))
