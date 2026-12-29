"""The critic with yes/no questions: what a model may answer, and the score code computes."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from campaign_forge.agents.library import CriticAgent
from campaign_forge.agents.library.common import feedback_section
from campaign_forge.agents.library.critic import (
    MUST_CAP,
    ChecklistVerdict,
    JudgeAnswer,
    checked,
    review_score,
)
from campaign_forge.agents.schemas import BRIEF_KIND, CORE_COPY_KIND, PLAN_KIND
from campaign_forge.core.agent import AgentOutput
from campaign_forge.domain import ReviewResult
from campaign_forge.domain.review import REVIEW_KIND, ReviewAnswer
from campaign_forge.evaluation.checklists import (
    CHECKLISTS,
    DEFAULT_CHECKLIST,
    LONGEST_LIST,
    OPTION_QUESTIONS,
    Question,
    checklist_for,
)
from campaign_forge.orchestration import default_registry
from campaign_forge.orchestration.templates import BUILTIN_TEMPLATES
from campaign_forge.providers import FakeProvider
from campaign_forge.services.findings import readable

from .agent_helpers import BRIEF, artifact, offline_answer, run_context, sources_of

COPY = {
    **offline_answer("copywriter"),
    "tagline": "EcoSip: cold for 24 hours",
    "body_copy": "Fill the bottle once.\n\nIt is still *cold* at the summit, for only 9 euros.",
}
QUESTIONS = checklist_for(CORE_COPY_KIND)


def _answers(**changed: dict[str, Any]) -> str:
    """An answer to every question: yes, except for ``q<number>=...``."""
    answers = [
        {"question": n, "quote": "", "reason": "", "answer": "yes", **changed.get(f"q{n}", {})}
        for n in range(1, len(QUESTIONS) + 1)
    ]
    return json.dumps({"answers": answers, "instructions": "Remove the price."})


def _review(*answers: str, **inputs: Any) -> tuple[ReviewResult, AgentOutput, FakeProvider]:
    script = list(answers)
    ctx, fake = run_context(lambda request: script.pop(0))
    subject = {"subject": artifact(CORE_COPY_KIND, COPY), "brief": artifact(BRIEF_KIND, BRIEF)}
    output = CriticAgent().run({**subject, **inputs}, ctx)
    return output.artifact.as_model(ReviewResult), output, fake


# --------------------------------------------------------------------------- #
# The questions
# --------------------------------------------------------------------------- #
def test_every_reviewed_kind_of_text_has_its_own_questions() -> None:
    registry = default_registry()
    reviewed = {
        registry.spec(step.agent).output_kind
        for info in BUILTIN_TEMPLATES.values()
        for step in info.build().steps
        if step.review
    }
    assert reviewed and reviewed <= set(CHECKLISTS)
    assert checklist_for("x.y@1") == DEFAULT_CHECKLIST


def test_nobody_is_asked_about_a_part_of_the_brief_that_the_writer_never_got() -> None:
    """A marketing plan is written without the tone, and the critic gets no tone either."""
    asked = checklist_for(PLAN_KIND, {"product_name", "goal", "channels"})
    assert [q for q in DEFAULT_CHECKLIST if q not in asked] == [
        q for q in DEFAULT_CHECKLIST if "tone" in q.text
    ]
    assert checklist_for(PLAN_KIND, {"goal", "tone"}) == DEFAULT_CHECKLIST

    registry = default_registry()
    for spec in registry.specs():
        for item in spec.inputs:
            if item.name == "brief" and item.fields is not None and "tone" not in item.fields:
                questions = checklist_for(spec.output_kind, item.fields)
                assert not any(" tone" in q.text for q in questions), spec.id


def test_the_critic_leaves_out_the_question_that_nobody_can_answer() -> None:
    plan = artifact(PLAN_KIND, offline_answer("marketing_strategist"))
    brief = artifact(BRIEF_KIND, BRIEF)
    part = {name: value for name, value in brief.data.items() if name != "tone"}
    for given, asks in ((brief, True), (brief.model_copy(update={"data": part}), False)):
        ctx, fake = run_context()
        CriticAgent().run({"subject": plan, "brief": given}, ctx)
        assert ("in the tone that" in fake.requests[0].messages[-1].content) is asks


def test_an_option_of_the_brief_is_asked_about_only_where_it_says_something() -> None:
    """And only for a text that people read. A plan is for the team, in English."""
    needed = {"product_name", "goal", "tone"}
    for question in OPTION_QUESTIONS:
        assert question.must and question.about is not None
        asked = checklist_for(CORE_COPY_KIND, {*needed, question.about})
        assert asked == (*checklist_for(CORE_COPY_KIND), question)
        assert checklist_for(PLAN_KIND, {*needed, question.about}) == DEFAULT_CHECKLIST
    assert checklist_for(CORE_COPY_KIND, needed) == checklist_for(CORE_COPY_KIND)


@pytest.mark.parametrize("kind", [*CHECKLISTS, "x.y@1"])
def test_questions_are_few_and_the_facts_come_first(kind: str) -> None:
    questions = checklist_for(kind)
    assert questions[0].must and "given in the brief" in questions[0].text
    assert len({q.text for q in questions}) == len(questions)
    assert all(q.short.endswith("?") and q.text.startswith(q.short) for q in questions)


# --------------------------------------------------------------------------- #
# The score
# --------------------------------------------------------------------------- #
def _answered(*answers: tuple[bool | None, bool]) -> list[ReviewAnswer]:
    return [ReviewAnswer(question="q", passed=passed, must=must) for passed, must in answers]


@pytest.mark.parametrize(
    "answers, score",
    [
        ([(True, True), (True, False), (True, False), (False, False)], 0.75),
        ([(False, True), *[(True, False)] * 9], MUST_CAP),  # a must question caps the score
        ([(False, True), (False, False), (True, False)], 0.333),
        ([(None, True), (True, False)], 1.0),  # what does not count is left out
        ([(None, True), (None, False)], 0.0),  # no usable answer is not a good review
    ],
)
def test_code_computes_the_score(answers: list[tuple[bool | None, bool]], score: float) -> None:
    assert review_score(_answered(*answers)) == score


@pytest.mark.parametrize("kind", [*CHECKLISTS, "x.y@1"])
def test_two_no_cause_a_revision_and_one_only_at_a_must_question(kind: str) -> None:
    [threshold] = {
        step.review.threshold
        for info in BUILTIN_TEMPLATES.values()
        for step in info.build().steps
        if step.review
    }
    others = [(True, False)] * (len(checklist_for(kind)) - 2)
    assert review_score(_answered((False, False), (True, False), *others)) >= threshold
    assert review_score(_answered((False, False), (False, False), *others)) < threshold
    assert review_score(_answered((False, True), (True, False), *others)) < threshold


def test_the_questions_of_the_brief_do_not_make_another_no_count_for_less() -> None:
    options = [(True, True)] * len(OPTION_QUESTIONS)
    longest = [(False, False), (False, False), *[(True, False)] * (LONGEST_LIST - 2)]
    assert review_score(_answered(*longest, *options)) == review_score(_answered(*longest))


def test_a_missing_key_message_sends_a_text_back() -> None:
    """There is nothing to quote, and one such no is enough."""
    brief = {**BRIEF.model_dump(mode="json"), "key_messages": ["Free returns for 30 days"]}
    number = len(QUESTIONS) + 1
    answers = json.loads(_answers())
    no = {"question": number, "quote": "", "reason": "Not said.", "answer": "no"}
    answers["answers"].append(no)
    review, _, fake = _review(json.dumps(answers), brief=artifact(BRIEF_KIND, brief))
    assert (
        f"\n{number}. Does the work say every key message" in fake.requests[0].messages[1].content
    )
    assert review.score == MUST_CAP
    [issue] = review.issues
    assert issue.startswith("Does the work say every key message") and "Not said." in issue


@pytest.mark.parametrize(
    "quote, counts",
    [
        ("for only 9 euros", True),
        ("It is still cold at the summit", True),  # the text has it in *italics*
        ("Fill the bottle ... for only 9 euros", True),
        ("body: 'for only 9 euros'", True),
        ("cold", True),
        ("", True),  # something is missing in the text, so there is nothing to quote
        ("N/A", True),
        ("free shipping worldwide", False),
        ("old", False),  # a part of a word is not a quote
    ],
)
def test_a_no_with_words_that_are_not_in_the_text_does_not_count(quote: str, counts: bool) -> None:
    answer = JudgeAnswer(question=1, quote=quote, answer="no")
    [result] = checked([Question("Is it fine?")], [answer], COPY["body_copy"])
    assert result.passed is (False if counts else None)


@pytest.mark.parametrize("quote", ["", "N/A"])
def test_a_no_about_a_claim_counts_only_with_the_claim(quote: str) -> None:
    """As openai/gpt-oss-120b on 2026-12-29: it turned the question round, so that a text without
    the price got a "no", and the writer was asked to add it."""
    reason = "Price and return guarantee not mentioned"
    review, output, _ = _review(_answers(q1={"answer": "no", "quote": quote, "reason": reason}))
    assert review.score == 1.0 and not review.issues
    assert review.checklist[0].passed is None and review.checklist[0].reason == reason
    assert any(note.startswith("1 question(s) not counted") for note in output.notes)


def test_questions_about_what_the_text_says_ask_for_a_quote() -> None:
    questions = {q for kind in [*CHECKLISTS, "x.y@1"] for q in checklist_for(kind)}
    questions |= {*OPTION_QUESTIONS}
    asks = {q for q in questions if "Answer no only if you can quote" in q.text}
    assert asks == {q for q in questions if q.quoted} and len(asks) == 4


# --------------------------------------------------------------------------- #
# The agent
# --------------------------------------------------------------------------- #
def test_a_failed_question_reaches_the_writer_with_its_quote_and_reason() -> None:
    no = {"answer": "no", "quote": "for only 9 euros", "reason": "The brief has no price."}
    review, output, fake = _review(_answers(q1=no))
    assert review.score == MUST_CAP
    assert review.summary == "5 of 6 questions answered with yes."
    [issue] = review.issues
    assert issue.startswith("Is every property, price,")
    assert issue.endswith('? "for only 9 euros" The brief has no price.')
    assert review.instructions == "Remove the price."
    assert output.notes[:2] == (f"{review.summary} 0 critical check failure(s).", issue)
    assert len(review.checklist) == 6

    prompt = fake.requests[0].messages[1].content
    assert "campaign brief" in prompt and "It is still *cold*" in prompt
    assert all(f"\n{n}. {q.text}" in prompt for n, q in enumerate(QUESTIONS, 1))
    markdown = review.to_markdown()
    assert f"- no: {issue}" in markdown and markdown.count("for only 9 euros") == 1
    assert (
        "- yes: Does the first sentence of the primary message say what the reader gains?"
        in markdown
    )


def test_an_answer_that_does_not_count_is_noted() -> None:
    review, output, _ = _review(_answers(q1={"answer": "no", "quote": "half price today only"}))
    assert review.score == 1.0 and not review.issues
    assert review.checklist[0].passed is None
    assert "- not counted: Is every property" in review.to_markdown()
    assert any(note.startswith("1 question(s) not counted") for note in output.notes)


def test_nothing_is_to_be_changed_when_no_answer_counts_against_the_text() -> None:
    """gemini-3.1-flash-lite, 2026-12-29: a "no" without a quote about a good text was not
    counted, but the writer and the page were still told to add the price."""
    no_price = {"answer": "no", "reason": "The price is not in the text."}
    review, output, _ = _review(_answers(q1=no_price))
    assert (review.score, review.issues, review.instructions) == (1.0, (), "")
    feedback = feedback_section({"feedback": output.artifact})
    assert "Remove the price" not in feedback + readable(output.artifact)
    # An automated check that failed is a reason of its own.
    leak_proof = artifact(CORE_COPY_KIND, {**COPY, "tagline": "EcoSip is leak-proof"})
    review, _, _ = _review(_answers(q1=no_price), subject=leak_proof)
    assert (review.issues, review.instructions) == ((), "Remove the price.")


def test_missing_and_repeated_answers_are_repaired_once() -> None:
    short = json.dumps({"answers": [{"question": 1, "answer": "yes"}] * 2})
    review, _, fake = _review(short, _answers())
    assert review.score == 1.0 and len(fake.requests) == 2
    assert "each of the questions 1 to 6 exactly once" in fake.requests[1].messages[-1].content


def test_without_a_repair_left_most_of_the_answers_are_enough() -> None:
    def some(count: int) -> str:
        answers = [{"question": n, "answer": "yes"} for n in range(1, count + 1)]
        return json.dumps({"answers": [*answers, {"question": 99, "answer": "no"}]})

    review, _, _ = _review(some(3), some(3))
    assert [a.passed for a in review.checklist] == [True] * 3 + [None] * 3
    with pytest.raises(Exception, match="exactly once"):
        _review(some(2), some(2))


@pytest.mark.parametrize("value, answer", [(True, "yes"), (False, "no"), (" Yes. ", "yes")])
def test_other_ways_to_write_yes_and_no(value: Any, answer: str) -> None:
    assert JudgeAnswer(question=1, answer=value).answer == answer


def test_an_answer_that_is_neither_yes_nor_no_is_refused() -> None:
    with pytest.raises(ValidationError):
        ChecklistVerdict.model_validate({"answers": [{"question": 1, "answer": "partly"}]})


def test_the_critic_sees_the_users_own_documents() -> None:
    """The facts of a repurposed text are in its source, not in the brief."""
    _, output, fake = _review(_answers(), sources=sources_of(("launch.md", "It costs 9 euros.")))
    assert "It costs 9 euros." in fake.requests[0].messages[1].content
    assert not any("of your sources" in note for note in output.notes)

    long = sources_of(("launch.md", "word " * 3000))
    _, output, fake = _review(_answers(), sources=long)
    assert "The source material goes on" in fake.requests[0].messages[1].content
    assert any("of your sources" in note for note in output.notes)


def test_reviewed_steps_with_sources_give_them_to_the_critic() -> None:
    inputs = {i.name for i in CriticAgent.spec.inputs}
    for info in BUILTIN_TEMPLATES.values():
        for step in info.build().steps:
            if step.review:
                assert set(step.inputs) & {"brief", "brand", "sources"} <= inputs


def test_a_saved_review_with_scores_still_opens() -> None:
    saved = {"score": 0.5, "summary": "Rubric score 0.50.", "issues": ["generic headlines"]}
    review = artifact(REVIEW_KIND, saved).as_model(ReviewResult)
    assert review.checklist == ()
    assert "Questions" not in review.to_markdown()
    assert "- generic headlines" in review.to_markdown()
