"""Items of one text that say the same (ADR-059): found by code, repaired once, never silent."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.fields import BANNED_TERMS
from campaign_forge.agents.library import (
    AdCopyAgent,
    EmailMarketingAgent,
    LandingPageAgent,
    OptionWriterAgent,
    ProductDescriptionAgent,
    SocialMediaAgent,
)
from campaign_forge.agents.library.common import StructuredAgent
from campaign_forge.agents.repeats import repeatable, repeats_in
from campaign_forge.agents.schemas import (
    AUDIENCE_KIND,
    BRIEF_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    MODELS_BY_KIND,
)
from campaign_forge.core import AgentOutput
from campaign_forge.domain import BRAND_KIND, Artifact, BrandProfile
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.refine import (
    CHANGE_INPUT,
    CHANGE_KIND,
    OPTION_REQUEST_INPUT,
    OPTION_REQUEST_KIND,
    OptionRequest,
    TextChange,
    TextOptions,
)
from campaign_forge.domain.review import PREVIOUS_DRAFT_INPUT
from campaign_forge.domain.wording import says_the_same
from campaign_forge.evaluation.checks import check_artifact, critical_failures
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration.edits import edited_artifact
from campaign_forge.services.notes import notes_for

from .agent_helpers import artifact, offline_answer, run_context

ROOT = Path(__file__).parents[1]
#: What the writer read when it wrote one body into three emails, and those emails.
GIVEN = json.loads((ROOT / "evals/repeats_brief.json").read_text(encoding="utf-8"))
EMAILS: dict[str, Any] = GIVEN["emails"]
BODY: str = EMAILS["emails"][0]["body"]
BRAND = BrandProfile.model_validate(GIVEN["brand"])
BRIEF = CampaignBrief.model_validate(GIVEN["brief"])
REQUIRED = "Hand wash only."
ALLOWED = repeatable(BRAND, BRIEF.product_name, ("Cold for 24 hours",))
#: Three options for one of these bodies, from the same model.
IN_OTHER_WORDS = (
    "A 0.5 litre steel bottle that keeps water cold for 24 hours. Available for 29 EUR with a "
    "2-year warranty, it comes ready for every day. Hand wash only.",
    "Keep your water cold for 24 hours with a 0.5 litre steel bottle. It costs 29 EUR, includes "
    "a 2-year warranty, and joins you every day. Hand wash only.",
    "This 0.5 litre steel bottle keeps water cold for 24 hours. Priced at 29 EUR with a 2-year "
    "warranty, it supports your routine every day. Hand wash only.",
)
#: One point each, from the same facts.
POINTS = (
    "You fill it before the first train. At five in the afternoon the water is still cold.",
    "It holds half a litre: enough for the way there, and it stands next to a laptop.",
    "It costs 29 EUR once. If something breaks in the first two years, we replace it.",
)


# --------------------------------------------------------------------------- #
# The measure
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        (BODY, BODY, True),
        (BODY, BODY.upper().replace(".", " !"), True),
        (IN_OTHER_WORDS[0], IN_OTHER_WORDS[2], True),
        (POINTS[0], POINTS[1], False),
        # The sentence that has to be in both is most of each: what is left is compared.
        (f"{BRAND.voice} It holds half a litre.", f"{BRAND.voice} It costs 29 EUR.", False),
        # Too short to compare, unless they are equal.
        ("It costs 29 EUR and is blue.", "It costs 29 EUR and is green.", False),
        ("It costs 29 EUR and is blue.", "It costs 29 EUR and is blue", True),
        ("Yes, it does.", "Yes, it does.", False),
        # Equal is equal, also when nothing is left without what may repeat.
        ("Hand wash only. Cold for 24 hours.", "Hand wash only. Cold for 24 hours.", True),
        ("", "", False),
    ],
)
def test_two_texts_say_the_same(one: str, other: str, same: bool) -> None:
    allowed = (*ALLOWED, BRAND.voice)
    assert says_the_same(one, other, allowed) is says_the_same(other, one, allowed) is same


def test_what_the_brand_and_the_brief_ask_for_may_be_in_every_item() -> None:
    long = "Wash it by hand with cold water, and never put it into a dishwasher or a microwave."
    emails = {"emails": [{"body": f"{point} {long}"} for point in POINTS]}
    one_line = {"emails": [{"body": f"{long} Order now{end}"} for end in (" for 29 EUR.", ".")]}
    assert repeats_in(emails, [long]) == []
    # Without the rule of the brand, it would be a repeat.
    assert [repeat.message for repeat in repeats_in(one_line)] == [
        "email 2 says the same as email 1"
    ]
    assert repeats_in(one_line, [long]) == []
    assert ALLOWED == (REQUIRED, "Cold for 24 hours", "Lento bottle")


def test_an_item_is_compared_with_the_ones_for_the_same_readers() -> None:
    def ads(*platforms: str) -> dict[str, Any]:
        return {"variants": [{"platform": p, "primary_text": BODY} for p in platforms]}

    assert repeats_in(ads("Instagram", "Google Ads")) == []
    found = repeats_in(ads("Instagram", "Google Ads", "instagram", "Instagram"))
    assert [(r.path, r.earlier_path) for r in found] == [
        ("variants.2.primary_text", "variants.0.primary_text"),
        ("variants.3.primary_text", "variants.0.primary_text"),
    ]
    assert found[0].message == "ad 3 says the same as ad 1"


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"emails": None},
        {"posts": 4, "faq": ["a line", 3, None]},
        {"bullets": [{"text": BODY}, {"text": BODY}]},
        {"benefits": [{"text": None}, {"text": None}]},
    ],
)
def test_other_results_have_no_repeats(data: dict[str, Any]) -> None:
    assert repeats_in(data) == []


#: Which lists of the saved run have items that say the same. Each is one for a reader too: the
#: second is the same text word for word, the other two have the same facts in the same order.
SAVED = {
    "bottle with ads": ["ad 2 says the same as ad 1"],
    "jacket with ads": ["ad 6 says the same as ad 5"],
    "invoices with email": ["email 3 says the same as email 1"],
}


def test_real_sequences_are_no_repeats() -> None:
    """18 lists that a live model wrote (docs/BENCHMARKS.md): three found, none by mistake."""
    briefs = {
        product["id"]: product["brief"]
        for product in json.loads((ROOT / "evals/writer_briefs.json").read_text(encoding="utf-8"))
    }
    report = ROOT / "docs/benchmarks/2026-12-29-writers-gemini-live.json"
    lists = found = 0
    for row in json.loads(report.read_text(encoding="utf-8")):
        if row["writer"] == "copy":
            continue
        name = f"{row['product']} {row['way']} {row['writer']}"
        data = _items(row["writer"], row["text"])
        assert all(3 <= len(items) <= 7 for items in data.values()), name
        allowed = repeatable(None, briefs[row["product"]]["product_name"], ())
        repeats = [repeat.message for repeat in repeats_in(data, allowed)]
        assert repeats == SAVED.get(name, []), name
        lists, found = lists + 1, found + bool(repeats)
    assert (lists, found) == (18, 3)


def _items(writer: str, text: str) -> dict[str, Any]:
    """The items of a text that was saved as it is shown."""
    if writer == "email":
        parts = re.split(r"^### Email \d+: .*$", text, flags=re.MULTILINE)[1:]
        aside = ("**Preview", "**Call", "_Note")
        blocks = [[b for b in p.strip().split("\n\n") if not b.startswith(aside)] for p in parts]
        return {"emails": [{"body": "\n\n".join(block)} for block in blocks]}
    lines = [line for line in text.splitlines() if line.startswith("| ")][2:]
    rows = [[cell.strip() for cell in line.strip("| ").split(" | ")] for line in lines]
    if writer == "ads":
        return {"variants": [{"platform": row[0], "primary_text": row[2]} for row in rows]}
    return {"posts": [{"platform": row[2], "caption": row[4]} for row in rows]}


# --------------------------------------------------------------------------- #
# A writer is asked once
# --------------------------------------------------------------------------- #
def _with(items: str, field: str, texts: tuple[str, ...], data: dict[str, Any]) -> dict[str, Any]:
    """``data`` with these texts as the items, each like the first item in the rest."""
    first = data[items][0]
    return {**data, items: [{**first, field: text} if field else text for text in texts]}


def _write(
    agent: type[StructuredAgent], answers: list[dict[str, Any]], **more: Artifact
) -> tuple[AgentOutput, list[Any]]:
    left = iter(answers)
    context, fake = run_context(lambda _: json.dumps(next(left)))
    inputs = {
        "brief": artifact(BRIEF_KIND, BRIEF),
        "brand": artifact(BRAND_KIND, BRAND),
        "copy": artifact(CORE_COPY_KIND, GIVEN["copy"]),
        "audience": artifact(AUDIENCE_KIND, GIVEN["audience"]),
        **more,
    }
    return agent().run(inputs, context), fake.requests


def _emails(*bodies: str) -> dict[str, Any]:
    emails = [{**email, "body": body} for email, body in zip(EMAILS["emails"], bodies, strict=True)]
    return {**EMAILS, "emails": emails}


GOOD = _emails(*(f"{point} {REQUIRED}" for point in POINTS))


def test_a_writer_gives_every_email_a_point_of_its_own_when_it_is_asked() -> None:
    """The answer of the live run: three purposes, three subjects, one body."""
    output, requests = _write(EmailMarketingAgent, [EMAILS, GOOD])
    assert len(requests) == 2
    asked = requests[1].messages[-1].content
    assert "email 2 says the same as email 1; email 3 says the same as email 1" in asked
    assert "leave out the facts that this point does not need" in asked
    assert [email["body"] for email in output.artifact.data["emails"]] == [
        email["body"] for email in GOOD["emails"]
    ]
    assert not [note for note in output.notes if "says the same" in note]
    # The same rule stands in the task, so that a second call is the exception.
    task = requests[0].messages[1].content
    assert "Each email makes one point of its own" in task
    assert "No body repeats another one or the core copy." in task
    # With few facts, the day of the reader gives an email something to say.
    assert "a body of 40 to 90 words" in task
    assert "For each body, first take one given fact. Then look in the brief" in task
    assert "A problem that no fact answers stays out" in task


@pytest.mark.parametrize("second", [EMAILS, {"name": "no emails", "emails": []}])
def test_after_a_repair_that_failed_the_text_is_kept_and_the_run_says_so(
    second: dict[str, Any],
) -> None:
    output, requests = _write(EmailMarketingAgent, [EMAILS, second])
    assert len(requests) == 2 and len(output.artifact.data["emails"]) == 3
    assert "email 2 says the same as email 1" in output.notes
    assert "email 3 says the same as email 1" in output.notes


CASES: dict[str, tuple[type[StructuredAgent], str, str, str, str]] = {
    "ads": (AdCopyAgent, "ad_copy", "variants", "primary_text", "ad"),
    "social": (SocialMediaAgent, "social_media", "posts", "caption", "post"),
    "benefits": (LandingPageAgent, "landing_page", "benefits", "text", "benefit"),
    "faq": (LandingPageAgent, "landing_page", "faq", "answer", "answer"),
    "bullets": (ProductDescriptionAgent, "product_description", "bullets", "", "bullet"),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_every_text_with_items_is_asked_for_again(case: str) -> None:
    agent, name, items, field, noun = CASES[case]
    draft = offline_answer(name)
    for item in draft[items]:
        if isinstance(item, dict) and "platform" in item:
            item["platform"] = "Instagram"  # The writer is held to the channels of the brief.
    brief = artifact(BRIEF_KIND, BRIEF.model_copy(update={"channels": ["Instagram"]}))
    bad = _with(items, field, (POINTS[0], POINTS[1], POINTS[0]), draft)
    good = _with(items, field, POINTS, draft)
    output, requests = _write(agent, [bad, good], brief=brief)
    assert len(requests) == 2
    assert f"{noun} 3 says the same as {noun} 1" in requests[1].messages[-1].content
    assert repeats_in(output.artifact.data) == []


def test_a_repeat_and_a_banned_term_are_repaired_together() -> None:
    bad = _emails(*[f"{BODY} It is leak-proof."] * 3)
    _, requests = _write(EmailMarketingAgent, [bad, GOOD])
    asked = requests[1].messages[-1].content
    assert "leak-proof" in asked and "email 3 says the same as email 1" in asked


# --------------------------------------------------------------------------- #
# A person is never held to it
# --------------------------------------------------------------------------- #
def test_a_text_of_a_person_and_a_saved_one_may_repeat_itself() -> None:
    saved = artifact(EMAIL_KIND, GOOD)
    edited = edited_artifact(saved, EMAILS)
    assert len({email["body"] for email in edited.data["emails"]}) == 1
    for context in (None, {BANNED_TERMS: BRAND.banned_terms}):
        MODELS_BY_KIND[EMAIL_KIND].model_validate(EMAILS, context=context)


def test_a_person_sees_it_at_the_text() -> None:
    brief = BriefDraft(product_name=BRIEF.product_name, key_messages=["Cold for 24 hours"])
    notes = [n for n in notes_for(EMAILS, brief=brief, brand=BRAND) if n.source == "repeat"]
    assert [note.path for note in notes] == ["emails.1.body", "emails.2.body"]
    assert notes[1].message == (
        "Email 3 says the same as email 1, or nearly the same. Give it a point of its own."
    )
    assert notes[1].quote == "The Lento bottle is a 0.5 litre steel"
    # There are no words that a person could mark as right.
    assert not any(note.can_accept for note in notes)
    assert not [n for n in notes_for(GOOD, brief=brief, brand=BRAND) if n.source == "repeat"]
    # Also without a brief and a brand, as for a text that was only pasted.
    assert [note.source for note in notes_for({"bullets": [POINTS[0], POINTS[0]]})] == ["repeat"]


def test_the_critic_gets_it_as_advice() -> None:
    results = {r.name: r for r in check_artifact(artifact(EMAIL_KIND, EMAILS), BRIEF)}
    failed = results["no_repeats"]
    assert not failed.passed and not failed.critical
    assert failed.detail == "email 2 says the same as email 1; email 3 says the same as email 1"
    assert not critical_failures([failed])
    good = check_artifact(artifact(EMAIL_KIND, GOOD), BRIEF, may_repeat=[REQUIRED])
    assert next(r for r in good if r.name == "no_repeats").passed
    # A text without such items has no such check.
    copy = check_artifact(artifact(CORE_COPY_KIND, GIVEN["copy"]), BRIEF)
    assert "no_repeats" not in {result.name for result in copy}


# --------------------------------------------------------------------------- #
# Changes on request and options
# --------------------------------------------------------------------------- #
def _change(
    draft: dict[str, Any], part: str, answers: list[dict[str, Any]]
) -> tuple[AgentOutput, list[Any]]:
    change = TextChange(item_id="itm-1", version=1, part=part, instruction="Say it simply.")
    return _write(
        EmailMarketingAgent,
        answers,
        **{
            PREVIOUS_DRAFT_INPUT: artifact(EMAIL_KIND, draft),
            CHANGE_INPUT: artifact(CHANGE_KIND, change),
        },
    )


def test_a_changed_part_does_not_become_a_copy_of_another_item() -> None:
    copied, new = GOOD["emails"][0]["body"], f"Half a litre, in steel. {REQUIRED}"
    output, requests = _change(GOOD, "emails.2.body", [{"item": copied}, {"item": new}])
    assert (
        "the new part says the same as email 1; give each one" in requests[1].messages[-1].content
    )
    assert output.artifact.data["emails"][2]["body"] == new
    # The whole email, and an earlier one that gets the words of a later one.
    for part, item, other in (
        ("emails.2", {"body": copied}, "email 1"),
        ("emails.0.body", GOOD["emails"][2]["body"], "email 3"),
    ):
        _, requests = _change(
            GOOD, part, [{"item": item}, {"item": new if "." in part[7:] else {"body": new}}]
        )
        assert f"says the same as {other}" in requests[1].messages[-1].content
    # Who insists gets it, with a note.
    output, requests = _change(GOOD, "emails.2.body", [{"item": copied}] * 2)
    assert len(requests) == 2 and "email 3 says the same as email 1" in output.notes


@pytest.mark.parametrize("part", ["emails.2.subject", "emails.2.body", ""])
def test_a_change_of_a_text_that_repeats_itself_already_is_no_second_call(part: str) -> None:
    """Nobody asked for the rest to change, so the rest is not a reason to ask again."""
    answer = {"item": "Order it this week"} if part.endswith("subject") else {"item": BODY}
    output, requests = _change(EMAILS, part, [answer if part else EMAILS])
    assert len(requests) == 1
    assert "email 3 says the same as email 1" in output.notes


def test_a_change_of_the_whole_text_is_held_to_it() -> None:
    _, requests = _change(GOOD, "", [EMAILS, GOOD])
    assert len(requests) == 2


def _options(
    draft: dict[str, Any], part: str, *answers: list[Any], wish: str = ""
) -> tuple[TextOptions, Any]:
    request = OptionRequest(
        item_id="itm-1", version=1, part=part, instruction=wish, kind=EMAIL_KIND, data=draft
    )
    left = iter(answers)
    context, fake = run_context(lambda _: json.dumps({"options": next(left)}))
    inputs = {
        "brief": artifact(BRIEF_KIND, BRIEF),
        "brand": artifact(BRAND_KIND, BRAND),
        OPTION_REQUEST_INPUT: artifact(OPTION_REQUEST_KIND, request),
    }
    output = OptionWriterAgent().run(inputs, context)
    return output.artifact.as_model(TextOptions), fake.requests


def test_an_option_that_says_the_same_in_other_words_is_no_option() -> None:
    """Three options of the live run for the body that all emails had."""
    result, requests = _options(EMAILS, "emails.2.body", [*IN_OTHER_WORDS, POINTS[2]])
    assert result.options == [IN_OTHER_WORDS[1], POINTS[2]]
    assert (result.dropped.same, len(requests)) == (2, 1)
    assert "Each option makes one point of its own" in requests[0].messages[1].content

    # If there is no other one, the writer is asked again, and it is told why.
    result, requests = _options(EMAILS, "emails.2.body", [IN_OTHER_WORDS[0]], [POINTS[0]])
    assert result.options == [POINTS[0]]
    assert "option 1 says the same as another one or as the text now" in (
        requests[1].messages[-1].content
    )


def test_an_option_may_say_the_same_if_the_person_said_how_it_should_be() -> None:
    """ "More formal" is a wish for the same in other words, but not for the same twice."""
    formal = IN_OTHER_WORDS[0]
    result, _ = _options(EMAILS, "emails.2.body", [formal, BODY, formal], wish="More formal")
    assert (result.options, result.dropped.same) == ([formal], 2)


@pytest.mark.parametrize(
    ("part", "told"),
    [("emails.2.body", True), ("emails.2", True), ("emails.2.subject", False), ("name", False)],
)
def test_options_for_a_body_look_for_the_moment_of_the_reader_too(part: str, told: bool) -> None:
    new = {"body": POINTS[2]} if part == "emails.2" else POINTS[2][:60]
    _, requests = _options(EMAILS, part, [new])
    assert (
        "For each option, first take one given fact." in requests[0].messages[1].content
    ) is told


def test_an_option_that_makes_an_email_repeat_another_one_is_no_option() -> None:
    nearly = f"{POINTS[0]} Always. {REQUIRED}"
    result, _ = _options(GOOD, "emails.2.body", [nearly, IN_OTHER_WORDS[0]])
    assert (result.options, result.dropped.same) == ([IN_OTHER_WORDS[0]], 1)
    whole = [{"subject": "New", "body": nearly}, {"subject": "New", "body": IN_OTHER_WORDS[0]}]
    result, _ = _options(GOOD, "emails.2", whole)
    assert ([o["body"] for o in result.options], result.dropped.same) == ([IN_OTHER_WORDS[0]], 1)
