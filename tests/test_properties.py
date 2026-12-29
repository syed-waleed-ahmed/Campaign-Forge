"""Absolute words about a product that neither the brief nor the documents have."""

from __future__ import annotations

import json
from typing import Any

import pytest

from campaign_forge.agents.library import CriticAgent
from campaign_forge.agents.schemas import BRIEF_KIND, EMAIL_KIND
from campaign_forge.domain import Artifact
from campaign_forge.evaluation.checks import check_artifact, critical_failures
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.evaluation.properties import Property, find_properties, not_given
from campaign_forge.models import CampaignBrief

from .agent_helpers import artifact, offline_answer, run_context, sources_of

BRIEF = CampaignBrief(
    product_name="EcoSip bottle",
    product_description="A steel water bottle, 0.5 litres. It keeps water cold for 24 hours.",
    target_audience="people who go to work by train or by bike",
    goal="orders in the online shop",
    tone="plain and friendly",
    channels=["email"],
)


def _quotes(found: list[Property]) -> list[str]:
    return [item.quote for item in found]


@pytest.mark.parametrize(
    "text, found",
    [
        # What gemini-3.5-flash-lite wrote about a bottle on 2026-12-29.
        ("We designed the bottle to be 100% leak-proof.", ["100% leak-proof"]),
        ("Zero leaks, zero worries in your bag", ["Zero leaks"]),
        ("No more leaks in your bag.", ["No more leaks"]),
        ("No leaks for your laptop, with a spill-free lid", ["No leaks", "spill-free"]),
        ("A waterproof case with a scratch-resistant screen", ["waterproof", "scratch-resistant"]),
        ("The water-repellent recycled polyester", ["water-repellent"]),
        ("BPA-free and dishwasher safe", ["BPA-free", "dishwasher safe"]),
        ("Certified, patented and lab-tested", ["Certified", "patented", "lab-tested"]),
        ("Made of medical-grade steel, and unbreakable", ["medical-grade", "unbreakable"]),
        ("100% denim and 100% dairy-free", ["100% denim", "100% dairy-free"]),
        # A light weight, about a bottle whose weight nobody gave: the same model.
        ("This 0.5 litre steel bottle adds almost no weight.", ["no weight"]),
        (
            "Every extra gram matters. It is cold without weighing you down.",
            ["without weighing you down"],
        ),
        ("Upgrade your commute with a lightweight bottle.", ["lightweight"]),
        ("This steel bottle weighs little and keeps water cold.", ["weighs little"]),
        ("Carrying a steel bottle adds minimal weight to your bag.", ["minimal weight"]),
        ("Sliding it into the side pocket adds minimal burden.", ["minimal burden"]),
        ("It reduces extra weight on your shoulder.", ["reduces extra weight"]),
        ("It slips into your bag without adding bulk.", ["without adding bulk"]),
        ("Sliding it inside adds very little bulk next to a laptop.", ["very little bulk"]),
        ("Ready to hold water without adding heavy bulk.", ["without adding heavy bulk"]),
        ("Easy hydration without unnecessary extra bulk.", ["without unnecessary extra bulk"]),
        ("It is lightweight so it will not weigh you down", ["lightweight", "not weigh you down"]),
        ("It won\u2019t weigh your bag down.", ["won\u2019t weigh your bag down"]),
    ],
)
def test_absolute_words_are_found(text: str, found: list[str]) -> None:
    assert _quotes(find_properties(text)) == found


@pytest.mark.parametrize(
    "text",
    [
        "100% of the energy for this packaging comes from renewable sources.",
        "Il 100% dell'energia viene da fonti rinnovabili.",
        "A foolproof recipe for a future-proof plan.",
        "Keep the proof of purchase, and proofread your invoice.",
        "Hands-free, worry-free and free for 14 days.",
        "Take our bottle on a test ride.",
        "The lid stays shut when the bag tips over.",
        "Carrying a heavy bag weighs you down on the way to work.",
        "A lamp with a warm light. There is no weight limit for the parcel.",
        "A minimal design. Write invoices without adding a second app.",
        "Order in bulk. The parcel reduces waste.",
        "There is no bulk discount.",
        "Easily seen by drivers on dark mornings.",  # a promise, but no word of the list
    ],
)
def test_other_sentences_are_not(text: str) -> None:
    assert find_properties(text) == []


def test_what_was_given_is_not_noted_however_it_is_written() -> None:
    text = "100% leakproof, 100% recycled, waterproof and BPA-free. Waterproof!"
    assert _quotes(not_given(text, ["Leak-proof, of recycled steel"])) == ["waterproof", "BPA-free"]
    assert _quotes(not_given(text, ["A water bottle"])) == [
        "100% leakproof",
        "100% recycled",
        "waterproof",
        "BPA-free",
    ]


@pytest.mark.parametrize(
    "given", ["It weighs 250 g.", "350g of steel", "A light jacket", "Weight: 1.2 kg"]
)
def test_a_weight_that_is_given_backs_what_is_said_about_it(given: str) -> None:
    text = "Lightweight, and it adds no weight."
    assert not_given(text, [given]) == []
    [found] = not_given(text, ["A steel bottle, 0.5 litres, 24 hours cold"])
    assert (found.quote, found.key) == ("Lightweight", "property:lightweight")


def _emails() -> Artifact:
    data = json.loads(json.dumps(offline_answer("email_marketing")))
    data["emails"][0]["body"] = "Hi, the EcoSip bottle is 100% leak-proof."
    return artifact(EMAIL_KIND, data)


def _check(**options: Any) -> Any:
    results = check_artifact(_emails(), BRIEF, **options)
    assert not critical_failures(results)
    return next(r for r in results if r.name == "properties_given")


def test_the_check_is_advice_and_knows_the_documents() -> None:
    assert not _check().passed and _check().detail == "not in the brief: '100% leak-proof'"
    assert _check(material="Our tests show that it is leak proof.").passed
    assert "properties_given" not in {r.name for r in check_artifact(_emails())}


def test_the_check_does_not_pass_a_text_in_another_language() -> None:
    def given(body: str) -> list[bool]:
        data = json.loads(json.dumps(offline_answer("email_marketing")))
        data["emails"][0]["body"] = body
        emails = artifact(EMAIL_KIND, data).model_copy(update={"language": "it"})
        return [r.passed for r in check_artifact(emails, BRIEF) if r.name == "properties_given"]

    assert given("La borraccia \u00e8 100% acciaio.") == []
    assert given("La borraccia \u00e8 BPA-free.") == [False]


@pytest.mark.parametrize("document", ["", "The lid is leak-proof."])
def test_the_critic_is_told_what_was_found(document: str) -> None:
    ctx, fake = run_context(offline_responder)
    inputs = {"subject": _emails(), "brief": artifact(BRIEF_KIND, BRIEF)}
    if document:
        inputs["sources"] = sources_of(("lid.txt", document))
    CriticAgent().run(inputs, ctx)
    prompt = fake.requests[0].messages[-1].content
    assert ("- properties_given: FAILED not in the brief: '100% leak-proof'" in prompt) is (
        not document
    )
