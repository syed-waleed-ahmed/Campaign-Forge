"""The review contract shared by critic agents and the orchestration engine.

A critic receives the artifact under review as its ``subject`` input and returns
a ``quality.review@1`` artifact whose payload is a :class:`ReviewResult`. When the
score is below the step's threshold, the engine re-runs the producing agent with
the review as its optional ``feedback`` input and the reviewed version as its
optional ``previous_draft`` input. It does this at most ``max_revisions`` times and
keeps the version with the best score.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

REVIEW_KIND = "quality.review@1"
REVIEW_SUBJECT_INPUT = "subject"
REVIEW_FEEDBACK_INPUT = "feedback"
#: The version the feedback is about. Only an agent that declares this input receives it.
PREVIOUS_DRAFT_INPUT = "previous_draft"


class ReviewResult(BaseModel):
    """A critic's verdict on one artifact."""

    model_config = ConfigDict(frozen=True)

    score: float = Field(ge=0.0, le=1.0)
    summary: str = Field(min_length=1, max_length=2000)
    issues: tuple[str, ...] = ()
    instructions: str = Field(default="", max_length=4000)
    #: The model that wrote the text also judged it: no other one was set up (ADR-059).
    same_model: bool = False

    def to_markdown(self) -> str:
        lines = [f"**Score:** {self.score:.2f}", self.summary]
        if self.issues:
            lines.append("**Issues:**\n" + "\n".join(f"- {issue}" for issue in self.issues))
        if self.instructions:
            lines.append(f"**Instructions:** {self.instructions}")
        if self.same_model:
            lines.append("_The model that wrote this text also judged it._")
        return "\n\n".join(lines)
