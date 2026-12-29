"""The critic: a checklist of yes/no questions per kind of text, scored by code (ADR-059).

1. **Checks by code** (:mod:`campaign_forge.evaluation.checks`): contract, injection echoes,
   grounding, platform limits. They are free and always give the same answer. A critical
   failure caps the score below every sensible threshold.
2. **A model answers questions** (:mod:`campaign_forge.evaluation.checklists`) about things a
   reader can point at in the text. It copies the words that decide each answer. A "no" whose
   words are not in the text is not counted.

Code computes the score: the share of questions with the answer yes. One "no" at a question
that makes a text unusable (``must``) caps it, so the engine asks for a revision.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from ...core.agent import AgentCategory, AgentOutput
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.review import REVIEW_KIND, REVIEW_SUBJECT_INPUT, ReviewAnswer, ReviewResult
from ...evaluation.checklists import LONGEST_LIST, Question, checklist_for
from ...evaluation.checks import check_artifact, critical_failures
from ...providers.base import CompletionRequest, ModelClass
from ...security.untrusted import frame_untrusted, with_untrusted_policy
from ..brief_rules import SELLING
from ..fields import context_of, may_leave_out
from .common import (
    CUT_NOTICE,
    OPTIONAL_BRAND,
    OPTIONAL_BRIEF,
    OPTIONAL_SOURCES,
    agent_output,
    brief_of,
    digest,
    fit_texts,
    framed_brand,
    framed_brief,
    framed_sources,
    make_spec,
    may_repeat,
    rendered,
    source_notes,
    source_text,
    with_options,
)
from .quality import (
    CRITICAL_FAILURE_CAP,
    MAX_REVIEW_CHARS,
    checks_text,
    judged_own_text,
    own_text_note,
)

#: The highest score of a text with a "no" at a question that it must pass.
MUST_CAP = 0.6
#: Validation-context key with the number of questions that were asked.
QUESTION_COUNT = "question_count"
#: What a model writes in place of a quote when something is missing in the text.
_NO_QUOTE = frozenset({"", "n a", "na", "none", "missing", "no quote", "empty", "null"})
#: This many words in a row show that a quote comes from the text, also when the model left
#: words out of it or added where they are.
_QUOTE_RUN = 3


class JudgeAnswer(BaseModel):
    """The answer to one numbered question. The words that decide it come before the answer."""

    question: int
    quote: str = Field(default="", max_length=1000)
    reason: str = Field(default="", max_length=1000)
    answer: Literal["yes", "no"]

    @field_validator("answer", mode="before")
    @classmethod
    def _yes_or_no(cls, value: Any) -> Any:
        if isinstance(value, bool):
            return "yes" if value else "no"
        return value.strip().rstrip(".").casefold() if isinstance(value, str) else value


class ChecklistVerdict(BaseModel):
    """What the judge returns: one answer per question, and what to change."""

    answers: list[JudgeAnswer] = Field(min_length=1, max_length=30)
    instructions: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def _each_question_once(self, info: ValidationInfo) -> ChecklistVerdict:
        count = context_of(info).get(QUESTION_COUNT)
        if count is None:
            return self
        first: dict[int, JudgeAnswer] = {}
        for answer in self.answers:
            first.setdefault(answer.question, answer)
        known = [first[number] for number in range(1, count + 1) if number in first]
        if len(known) < count or len(self.answers) > count:
            # Without a repair left, half of the answers are better than no review at all.
            if not may_leave_out(info) or len(known) < count / 2:
                raise ValueError(f"answer each of the questions 1 to {count} exactly once")
            self.answers = known
        return self


def _words(text: str) -> str:
    """The words of ``text`` only: Markdown, quotation marks and line breaks do not count."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def _is_in(quote: str, text: str) -> bool:
    """Whether the text has the quoted words, both as :func:`_words` returns them."""
    words = quote.split()
    size = min(_QUOTE_RUN, len(words))
    runs = (" ".join(words[start : start + size]) for start in range(len(words) - size + 1))
    return any(f" {run} " in f" {text} " for run in runs)


def checked(
    questions: Sequence[Question], answers: Sequence[JudgeAnswer], text: str
) -> tuple[ReviewAnswer, ...]:
    """The checklist with its answers. ``passed`` is ``None`` for one that does not count."""
    by_number = {answer.question: answer for answer in answers}
    words = _words(text)
    results = []
    for number, question in enumerate(questions, 1):
        answer = by_number.get(number)
        if answer is None:
            results.append(ReviewAnswer(question=question.short, must=question.must))
            continue
        quoted = _words(answer.quote)
        quote = "" if quoted in _NO_QUOTE else answer.quote.strip()
        passed: bool | None = answer.answer == "yes"
        if not passed and (not _is_in(quoted, words) if quote else question.quoted):
            passed = None  # the judge read words that are not there, or names none
        results.append(
            ReviewAnswer(
                question=question.short,
                must=question.must,
                passed=passed,
                quote=quote,
                reason=answer.reason.strip(),
            )
        )
    return tuple(results)


def review_score(checklist: Sequence[ReviewAnswer]) -> float:
    """The share of counted answers that are yes (0-1), capped by a "no" where it must be yes.

    A brief can add questions. They do not make a "no" to one of the others count for less.
    """
    counted = [item for item in checklist if item.passed is not None]
    if not counted:
        return 0.0
    wrong = sum(1 for item in counted if not item.passed)
    share = max(0.0, 1 - wrong / min(len(counted), LONGEST_LIST))
    if any(item.must and not item.passed for item in counted):
        share = min(share, MUST_CAP)
    return round(share, 3)


class CriticAgent:
    spec = make_spec(
        "critic",
        "Critic",
        "Checks any deliverable with code and with a list of yes/no questions for its kind.",
        category=AgentCategory.QUALITY,
        inputs=(with_options(OPTIONAL_BRIEF, *SELLING), OPTIONAL_BRAND, OPTIONAL_SOURCES),
        output_kind=REVIEW_KIND,
        capabilities=("review", "quality_assurance"),
        rubric=("calibration",),
        max_tokens=700,
        model_class=ModelClass.SMALL,
        prompt_version="3",
    )
    role: ClassVar[str] = (
        "You are a careful editor who checks marketing work against a list of questions. You "
        "judge only what is written there, and you quote it."
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        subject = inputs[REVIEW_SUBJECT_INPUT]
        brief = brief_of(inputs) if "brief" in inputs else None
        checks = check_artifact(
            subject, brief, material=source_text(inputs), may_repeat=may_repeat(inputs)
        )
        failures = critical_failures(checks)
        said = [name for name, value in inputs["brief"].data.items() if value] if brief else None
        questions = checklist_for(subject.kind, said)
        text = rendered(subject) or digest(subject)
        name = "work under review"
        fitted, cuts = fit_texts({name: text}, MAX_REVIEW_CHARS)
        brief_block = f"Campaign brief:\n{framed_brief(inputs)}\n\n" if brief else ""
        cut_sources = source_notes(inputs)
        sources = framed_sources(inputs)
        if cut_sources:
            sources += (
                "The source material goes on after this part. Do not count a fact against the "
                "work only because it is not in the part you see.\n\n"
            )
        numbered = "\n".join(f"{n}. {q.text}" for n, q in enumerate(questions, 1))
        user = (
            f"{brief_block}{sources}{framed_brand(inputs)}Work under review ({subject.kind}):\n"
            f"{frame_untrusted(fitted[name], label=name)}\n\n{CUT_NOTICE if cuts else ''}"
            f"Automated checks:\n{checks_text(checks)}\n\n"
            f"Questions:\n{numbered}\n\n"
            "Answer every question about the work with yes or no. Yes means that the work is "
            "fine on that point. Copy the words that decide the answer into 'quote', at most 12 "
            "words and exactly as they are in the work; leave it empty if something is missing. "
            "For a no, give the 'reason' in at most 15 words; for a yes, leave it empty. "
            "In 'instructions', say in one to three sentences what to change for every no and "
            "every failed automated check and nothing else, or leave it empty.\n\n"
            'Return ONLY a JSON object: {"answers": [{"question": 1, "quote": "...", '
            '"reason": "...", "answer": "yes"}], "instructions": "..."}'
        )
        system = with_untrusted_policy(f"{self.role} Respond with a single valid JSON object.")
        result = ctx.complete_structured(
            self.spec,
            CompletionRequest.from_prompts(system, user),
            ChecklistVerdict,
            validation_context={QUESTION_COUNT: len(questions)},
            avoid_model=subject.produced_by.model,
        )
        checklist = checked(questions, result.value.answers, text)
        score = review_score(checklist)
        if failures:
            score = min(score, CRITICAL_FAILURE_CAP)
        problems = [item.line() for item in checklist if item.passed is False]
        # The judge also writes what to change for a "no" that is not counted.
        to_change = bool(problems) or any(not check.passed for check in checks)
        own_text = judged_own_text(subject, result.responses[-1])
        counted = [item for item in checklist if item.passed is not None]
        summary = f"{len(counted) - len(problems)} of {len(counted)} questions answered with yes."
        review = ReviewResult(
            score=score,
            summary=summary,
            issues=(*(f"{c.name}: {c.detail}" for c in failures), *problems),
            instructions=result.value.instructions.strip() if to_change else "",
            same_model=own_text,
            checklist=checklist,
        )
        notes = [f"{summary} {len(failures)} critical check failure(s).", *problems, *cuts]
        if len(counted) < len(checklist):
            notes.append(
                f"{len(checklist) - len(counted)} question(s) not counted: not answered, or "
                "without words from the text that show it"
            )
        if own_text:
            notes.append(own_text_note(subject))
        return agent_output(self.spec, review, result.responses, notes=(*notes, *cut_sources))
