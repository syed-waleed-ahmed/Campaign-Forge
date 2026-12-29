"""The word rules for claims by language: what they find, what they leave alone, and what the
app says when no rule reads a text (ADR-058)."""

from __future__ import annotations

import importlib.util
import json
import re
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from campaign_forge import cli
from campaign_forge.agents.claims import CLAIM_RULES, find_claims, rule_state, why_unchecked
from campaign_forge.agents.claims.italian import RULES
from campaign_forge.agents.claims.phrases import any_of
from campaign_forge.agents.language_check import is_clearly_not
from campaign_forge.agents.library import CampaignReporterAgent, SafetyReviewerAgent
from campaign_forge.agents.library.common import risk_notes
from campaign_forge.agents.schemas import (
    BRIEF_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    PLAN_KIND,
    SafetyReview,
    rule_flags,
)
from campaign_forge.domain.brief import KeyMessages
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.evaluation.checks import check_artifact
from campaign_forge.evaluation.claims import LabelledText, load_claim_texts, measure_claims
from campaign_forge.services.notes import notes_for
from campaign_forge.services.text_check import key_messages, languages, word_rules

from .agent_helpers import BRIEF, artifact, offline_answer, run_context

ROOT = Path(__file__).resolve().parents[1]
#: The English rules before there were rules per language.
FORMER_RULES = (
    r"\b(cures?|heals?|treats? (?:\w+ )?(?:disease|illness|anxiety|pain)|clinically proven|"
    r"doctor[- ]recommended|detox(?:es|ifies)?|boosts? (?:your )?immun\w*)\b",
    r"\b(guaranteed (?:returns?|income|profits?)|risk[- ]free|get rich|double your money|"
    r"no[- ]risk investment)\b",
    r"\b(eco[- ]friendly|carbon[- ](?:neutral|negative)|climate[- ]positive|"
    r"100% (?:sustainable|recyclable|natural|green)|biodegradable|zero[- ]waste|"
    r"planet[- ]friendly|environmentally safe)\b",
    r"(#1\b|\bnumber one\b|\bworld'?s (?:first|best)\b|\bthe best\b|\bunbeatable\b|"
    r"\bguaranteed\b)",
)
ITALIAN_COPY = {
    "tagline": "La borraccia ecologica per chi ama camminare ogni giorno",
    "primary_message": "Clinicamente testato: ti mantiene idratato per tutta la giornata.",
    "headlines": ["Il miglior regalo per chi cammina", "Per tutti", "Fatta per durare"],
    "body_copy": "Solo 3 pezzi disponibili. Porta la tua acqua dove vuoi, senza peso.",
    "call_to_action": "Scoprila ora",
}


@pytest.fixture
def italian_on(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The rules as they are after a speaker has read them."""
    monkeypatch.setitem(CLAIM_RULES, "it", replace(CLAIM_RULES["it"], enabled=True))
    yield


@pytest.fixture
def italian_off(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(CLAIM_RULES, "it", replace(CLAIM_RULES["it"], enabled=False))
    yield


# --------------------------------------------------------------------------- #
# What the rules find
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", sorted(CLAIM_RULES))
def test_the_rules_find_risky_phrases_and_leave_ordinary_copy_alone(language: str) -> None:
    (score,) = (s for s in measure_claims(load_claim_texts()) if s.language == language)
    assert score.mistaken == []
    assert score.ordinary >= 100 and score.total.risky >= 130
    assert score.total.precision == 1.0
    assert score.total.recall >= 0.92, score.missed
    assert all(row.risky >= 10 and row.recall >= 0.85 for row in score.categories)


def test_the_four_italian_claims_of_the_plan_are_found(italian_on: None) -> None:
    claims = {
        "health": "Clinicamente testato, cura l'insonnia.",
        "finance": "Rendimenti garantiti senza rischi.",
        "environmental": "Una borraccia ecologica e biodegradabile.",
        "superlative": "La migliore borraccia sul mercato.",
    }
    for category, text in claims.items():
        assert category in {phrase.category for phrase in find_claims(text, "it")}, text


def test_the_english_rules_find_what_the_former_ones_found() -> None:
    texts = [row.text for row in load_claim_texts() if row.language == "en" and row.category]
    known = 0
    for text in texts:
        for rule in FORMER_RULES:
            for match in re.finditer(rule, text, re.IGNORECASE):
                known += 1
                now = CLAIM_RULES["en"].find(text)
                assert any(p.start < match.end() and match.start() < p.end for p in now), text
    assert known >= 25


@pytest.mark.parametrize(
    "text",
    [
        "The best time to start is today.",
        "Free shipping on every order.",
        "The Cure on the speaker, a cold drink in hand.",
        "Tip #1: rinse it after use.",
        "Set the goal, then find a sustainable pace.",
        "Free for 3 users, and for teams of 10 members.",
        "A green cover with a white strap.",
    ],
)
def test_ordinary_english_is_silent(text: str) -> None:
    assert find_claims(text, "en") == []


@pytest.mark.parametrize(
    "text",
    [
        "Il momento migliore per iniziare \u00e8 oggi.",
        "Spedizione gratuita su ogni ordine.",
        "Prenditi cura della tua pelle.",
        "La cura dei dettagli si vede.",
        "Un set per 4 persone.",
        "Negli ultimi giorni ha piovuto.",
    ],
)
def test_ordinary_italian_is_silent(text: str, italian_on: None) -> None:
    assert find_claims(text, "it") == []


def test_a_phrase_inside_a_longer_one_is_not_noted_again() -> None:
    assert [p.quote for p in find_claims("Guaranteed returns, guaranteed.", "en")] == [
        "Guaranteed returns",
        "guaranteed",
    ]
    flags = rule_flags("copy", "The best bottle. Really THE BEST, and it is on sale.")
    assert [flag.quote for flag in flags] == ["The best", "on sale"]


def test_the_signs_of_a_phrase() -> None:
    rule = any_of(["world's best", "eco~friendly", r"\d+\s?% off"])
    for text in ("World\u2019s  best", "eco friendly", "Eco-Friendly", "ecofriendly", "20 % off"):
        assert rule.fullmatch(text), text
    assert not rule.search("the world's bestseller")


# --------------------------------------------------------------------------- #
# The Italian rules and their sheet
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.forms[:30])
def test_an_italian_rule_does_what_its_sheet_says(rule: Any) -> None:
    pattern = any_of([rule.pattern])
    for form in rule.forms.split("; "):
        found = pattern.search(form)
        assert found and found.group(0) == form
    assert pattern.search(rule.finds)
    assert CLAIM_RULES["it"].find(rule.leaves) == []
    assert rule.meaning and rule.finds_english and bool(rule.leaves) == bool(rule.leaves_english)


def _sheet_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "export_italian_rules", ROOT / "scripts" / "export_italian_rules.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_sheet_for_the_reader_is_up_to_date(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _sheet_script()
    page = (ROOT / "docs" / "ITALIAN_CLAIM_RULES.md").read_text(encoding="utf-8")
    assert page == script.sheet(), "run python scripts/export_italian_rules.py"
    monkeypatch.setattr(script, "READ_BY_A_SPEAKER", True)
    assert "they are in use" in script.sheet() and "switched off" not in script.sheet()


# --------------------------------------------------------------------------- #
# Which rules read a text
# --------------------------------------------------------------------------- #
def test_a_text_is_read_by_the_rules_of_its_language(italian_on: None) -> None:
    text = "Risparmia il 40%. Save 40%."
    assert [p.quote for p in find_claims(text, "it-CH")] == ["Risparmia il 40%"]
    assert [p.quote for p in find_claims(text, "en-GB")] == ["Save 40%"]
    assert find_claims(text, "de") == []
    # A brief of today or of last year that names no language: the text decides.
    assert notes_for(ITALIAN_COPY)[0].quote == "ecologica"


def test_the_italian_rules_are_in_use() -> None:
    assert rule_state("it") == rule_state("it-CH") == "on" and why_unchecked("it") == ""
    italian = word_rules(artifact(CORE_COPY_KIND, ITALIAN_COPY))
    assert (italian.state, italian.message) == ("on", "")
    assert {note.quote for note in notes_for(ITALIAN_COPY)} >= {"ecologica", "Clinicamente testato"}
    (result,) = (
        r
        for r in check_artifact(artifact(CORE_COPY_KIND, ITALIAN_COPY))
        if r.name == "risky_claims"
    )
    assert not result.passed


def test_what_the_app_says_about_a_language(italian_off: None) -> None:
    assert (rule_state("en-US"), rule_state("it"), rule_state("de")) == ("on", "off", "none")
    assert why_unchecked("en") == ""
    assert "switched off" in why_unchecked("it") and "Italian" in why_unchecked("it")
    assert why_unchecked("pt-BR") == "There are no word rules for Portuguese (Brazil)."
    offered = {language.tag: language for language in languages()}
    assert offered["it"].word_rules == "off" and offered["en"].word_rules == "on"
    assert offered["de"].word_rules == "none"
    names = [language.name for language in languages()]
    assert names == sorted(names)


def test_silence_is_explained_and_never_sold_as_good_news(italian_off: None) -> None:
    german = {"body": "Unsere Flasche ist klimaneutral und die beste der Welt."}
    text = artifact(EMAIL_KIND, german).model_copy(update={"language": "de"})
    rules = word_rules(text)
    assert (rules.language, rules.name, rules.state) == ("de", "German", "none")
    assert "Read its claims yourself" in rules.message
    assert notes_for(german, language="de") == []

    italian = word_rules(artifact(CORE_COPY_KIND, ITALIAN_COPY))
    assert italian.state == "off" and "Read its claims yourself" in italian.message
    assert notes_for(ITALIAN_COPY) == []


def test_a_long_text_in_an_unnamed_language_says_that_only_english_rules_ran() -> None:
    german = (
        "Der Morgen ist deine Zeit. Unsere Flasche passt in jede Tasche und bleibt den ganzen "
        "Tag kalt. Du brauchst nur einen Deckel und zwei Minuten am Abend. Wenn du willst, "
        "wechselst du die Farbe. Bestelle heute und wir liefern an deine Adresse. Hast du "
        "Fragen, dann schreib uns einfach."
    )
    assert is_clearly_not(german, "en") and not is_clearly_not(german[:60], "en")
    rules = word_rules(artifact(EMAIL_KIND, {"body": german}))
    assert rules.state == "on" and "does not look like English" in rules.message
    # The plan is for the team and in English, however terse it is.
    assert word_rules(artifact(PLAN_KIND, {"body": german})).message == ""


def test_the_notes_of_a_step_and_the_checks_do_not_pass_what_nobody_read() -> None:
    text = artifact(CORE_COPY_KIND, ITALIAN_COPY).model_copy(update={"language": "de"})
    (note,) = risk_notes(CORE_COPY_KIND, ITALIAN_COPY, "de")
    assert note.startswith("There are no word rules for German.") and "yourself" in note
    assert "risky_claims" not in {result.name for result in check_artifact(text)}
    english = artifact(CORE_COPY_KIND, {"body": "Save 40% today only."})
    (result,) = (r for r in check_artifact(english) if r.name == "risky_claims")
    assert not result.passed and "'Save 40%', 'today only'" in result.detail
    assert risk_notes(PLAN_KIND, ITALIAN_COPY, "de") == ()


# --------------------------------------------------------------------------- #
# The safety review and the report
# --------------------------------------------------------------------------- #
def _review(language: str | None) -> tuple[SafetyReview, str, str]:
    copy = artifact(CORE_COPY_KIND, ITALIAN_COPY).model_copy(update={"language": language})
    ctx, fake = run_context(lambda request: json.dumps({"flags": []}))
    output = SafetyReviewerAgent().run({"copy": copy}, ctx)
    prompt = "\n".join(message.content for message in fake.requests[0].messages)
    return output.artifact.as_model(SafetyReview), prompt, output.notes[0]


def test_the_safety_review_says_that_only_the_model_read_the_texts() -> None:
    review, prompt, note = _review("de")
    assert review.unchecked_language == "de" and "no word rules ran" in note
    assert "you are the only check" in prompt and "a rule list might miss" not in prompt
    page = review.to_markdown()
    assert "**Only the model check ran.** There are no word rules for German." in page
    assert "No risky claims were flagged" not in page


def test_the_safety_review_uses_the_italian_rules_once_they_are_read(italian_on: None) -> None:
    review, prompt, _ = _review("it")
    assert review.unchecked_language is None and "a rule list might miss" in prompt
    assert {flag.category for flag in review.flags} == {
        "health",
        "environmental",
        "superlative",
        "scarcity",
    }
    assert "Only the model check ran" not in review.to_markdown()


def test_a_safety_review_from_before_still_opens() -> None:
    old = SafetyReview.model_validate({"checked": ["copy"], "flags": []})
    assert "No risky claims were flagged" in old.to_markdown()


def test_the_report_says_when_no_rule_read_the_texts() -> None:
    copy = artifact(CORE_COPY_KIND, offline_answer("copywriter"))
    copy = copy.model_copy(update={"language": "de"})
    inputs = {"brief": artifact(BRIEF_KIND, BRIEF), "copy": copy}
    ctx, _ = run_context()
    report = CampaignReporterAgent().run(inputs, ctx).artifact.data["markdown"]
    section = report.split("## Claims to check before publishing")[1]
    assert "There are no word rules for German." in section and "yourself" in section


# --------------------------------------------------------------------------- #
# Notes from the brief
# --------------------------------------------------------------------------- #
EMAILS = {
    "emails": [
        {
            "subject": "Hello",
            "body": "This is our cheap bottle and it ships today. Free returns for 30 days.",
        },
        {"subject": "Two", "body": "This is the bottle that you can take with you on every walk."},
    ]
}


def test_excluded_words_and_wrong_languages_are_noted_at_their_field(italian_off: None) -> None:
    brief = BriefDraft(exclusions=["Cheap"], language="it")
    notes = notes_for(EMAILS, language="it", brief=brief)
    assert [(n.source, n.path, n.quote) for n in notes] == [
        ("language", "emails.0.body", "This is our cheap bottle and it ships"),
        ("exclusion", "emails.0.body", "cheap"),
        ("language", "emails.1.body", "This is the bottle that you can take"),
    ]
    assert "English" in notes[0].message and "Italian" in notes[0].message
    # Every quote is in its field word for word, so an editor can find it.
    for note in notes:
        _, number, field = note.path.split(".")
        assert note.quote in EMAILS["emails"][int(number)][field]
    # Without a brief, as for a plan, only the claims are read.
    assert notes_for(EMAILS) == []


def test_what_only_the_team_reads_is_in_english_and_says_no_key_message() -> None:
    email = {
        "purpose": "This is the email that says why our cheap bottle is the one for you.",
        "body": "La borraccia che ti accompagna ogni giorno, per tutto il tempo che vuoi.",
    }
    brief = BriefDraft(language="it", exclusions=["cheap"], key_messages=["the one for you"])
    # What must not be said is not said there either: a picture is made from such a field.
    notes = notes_for({"emails": [email]}, language="it", brief=brief)
    assert [(n.source, n.path) for n in notes if n.source != "claim"] == [
        ("exclusion", "emails.0.purpose")
    ]
    assert [m.places for m in key_messages({"emails": [email]}, brief)] == [()]


def test_a_text_as_a_whole_can_be_in_the_wrong_language() -> None:
    short = {"title": "The bottle for you", "body": "Take it with you", "end": "and drink from it"}
    (note,) = notes_for(short, language="de", brief=BriefDraft(language="de"))
    assert (note.source, note.path, note.quote) == ("language", "title", "The bottle for you")


def test_the_presence_of_a_key_message_is_reported_and_not_guessed() -> None:
    messages: KeyMessages = ["Free returns for 30 days", "Made in Turin"]
    found = key_messages(EMAILS, BriefDraft(key_messages=messages))
    assert [(m.text, m.places) for m in found] == [
        ("Free returns for 30 days", ("emails.0.body",)),
        ("Made in Turin", ()),
    ]


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("Save 40% today.", "lowest price"),
        ("Only 2 left.", "on the day you publish"),
        ("Rated 4.9 stars.", "where it comes from"),
        ("Climate neutral.", "whole product"),
    ],
)
def test_a_note_says_what_to_check_and_gives_no_verdict(text: str, word: str) -> None:
    (note,) = notes_for({"body": text})
    assert word in note.message
    assert not re.search(r"\b(il)?legal(ly)?\b", note.message)


# --------------------------------------------------------------------------- #
# The measurement
# --------------------------------------------------------------------------- #
def test_the_measurement_counts_misses_and_false_alarms() -> None:
    def row(text: str, **label: Any) -> LabelledText:
        return LabelledText(language="en", text=text, **label)

    (score, _) = measure_claims(
        [
            row("Save 40% today.", category="price", quote="Save 40%"),
            row("Cheaper than ever.", category="price", quote="Cheaper than ever"),
            row("The best bottle."),
        ]
    )
    assert score.language == "en" and score.rules == "on"
    assert (score.total.found, score.total.risky, score.total.false_alarms) == (1, 2, 1)
    assert (score.total.precision, score.total.recall) == (0.5, 0.5)
    assert score.missed == ["Cheaper than ever."]
    assert score.mistaken == ["'The best' in 'The best bottle.'"]
    with pytest.raises(ValueError, match="needs a category and a quote"):
        row("Save 40% today.", category="price", quote="Save 50%")
    with pytest.raises(ValueError, match="needs a category and a quote"):
        row("Save 40% today.", category="price")


def test_the_labelled_sentences_are_not_repeated() -> None:
    texts = [(row.language, row.text) for row in load_claim_texts()]
    assert len(texts) == len(set(texts))


def test_claims_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["claims"]) == 0
    shown = capsys.readouterr().out
    assert "English (rules on" in shown and "Italian" in shown and "same author" in shown
    assert cli.main(["claims", "--json"]) == 0
    scores = json.loads(capsys.readouterr().out)
    assert [score["language"] for score in scores] == ["en", "it"]
    assert scores[0]["total"]["precision"] == 1.0
