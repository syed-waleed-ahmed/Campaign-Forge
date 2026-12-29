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


class ReviewAnswer(BaseModel):
    """One yes/no question of a review with its answer (ADR-059)."""

    model_config = ConfigDict(frozen=True)

    question: str
    #: Yes means that the text is fine here. ``None``: not answered, or not counted because
    #: the quoted words are not in the text.
    passed: bool | None = None
    #: One "no" here is enough for a revision.
    must: bool = False
    quote: str = ""
    reason: str = ""

    @property
    def mark(self) -> str:
        return {True: "yes", False: "no", None: "not counted"}[self.passed]

    def line(self) -> str:
        """The question and what decided the answer, on one line."""
        quote = f' "{self.quote}"' if self.quote else ""
        reason = f" {self.reason}" if self.reason else ""
        return " ".join(f"{self.question}{quote}{reason}".split())


class ReviewResult(BaseModel):
    """A critic's verdict on one artifact."""

    model_config = ConfigDict(frozen=True)

    score: float = Field(ge=0.0, le=1.0)
    summary: str = Field(min_length=1, max_length=2000)
    issues: tuple[str, ...] = ()
    instructions: str = Field(default="", max_length=4000)
    #: The model that wrote the text also judged it: no other one was set up (ADR-059).
    same_model: bool = False
    #: The questions behind the score. Empty for a review with scores from 1 to 5.
    checklist: tuple[ReviewAnswer, ...] = ()

    def to_markdown(self) -> str:
        lines = [f"**Score:** {self.score:.2f}", self.summary]
        if self.checklist:
            lines.append(
                "**Questions:**\n" + "\n".join(f"- {a.mark}: {a.line()}" for a in self.checklist)
            )
        answered = {answer.line() for answer in self.checklist}
        issues = [issue for issue in self.issues if issue not in answered]
        if issues:
            lines.append("**Issues:**\n" + "\n".join(f"- {issue}" for issue in issues))
        if self.instructions:
            lines.append(f"**Instructions:** {self.instructions}")
        if self.same_model:
            lines.append("_The model that wrote this text also judged it._")
        return "\n\n".join(lines)
