"""Where the optional fields of a brief (ADR-058) meet the fact sheet and the dates (ADR-048,
ADR-049)."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.agents.claims import CLAIM_RULES
from campaign_forge.api import create_app
from campaign_forge.config import isolated_settings
from campaign_forge.domain import Scope
from campaign_forge.domain.brief import duration_problem
from campaign_forge.domain.campaign import BriefDraft, CampaignDates
from campaign_forge.domain.facts import Fact, FactDraft, FactKind
from campaign_forge.evaluation.facts import FactSheet
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.notes import notes_for

from .agent_helpers import BRIEF

ME = Scope.local()
EURO = "\u20ac"
NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)


def _claims(*values: str) -> FactSheet:
    return FactSheet(
        Fact(
            id=f"fct-{number}",
            campaign_id="cmp-1",
            label=f"Claim {number}",
            kind=FactKind.CLAIM,
            value=value,
            created_at=NOW,
            updated_at=NOW,
        )
        for number, value in enumerate(values)
    )


# --------------------------------------------------------------------------- #
# Approved claims and the claim rules
# --------------------------------------------------------------------------- #
@pytest.fixture
def italian_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rules as they are after a speaker has read them."""
    monkeypatch.setitem(CLAIM_RULES, "it", replace(CLAIM_RULES["it"], enabled=True))


@pytest.mark.parametrize(
    ("language", "claim", "other"),
    [
        ("en", "Clinically proven to stay cold", "the best"),
        ("en", "Save 40% on every order", "biodegradable"),
        ("en", "Loved by 12,000 happy customers", "climate neutral"),
        ("en", "Rated 4.8 out of 5", "guaranteed"),
        ("it", "Clinicamente testato", "la migliore"),
        ("it", "Oltre 12.000 clienti soddisfatti", "biodegradabile"),
        ("it", "Una qualit\u00e0 che non teme confronti", "ecologica"),
        ("it", "Sconto del 20% su tutto", "a impatto zero"),
    ],
)
def test_an_approved_claim_silences_the_rules_for_its_words_only(
    italian_on: None, language: str, claim: str, other: str
) -> None:
    def noted(sheet: FactSheet) -> list[str]:
        data = {"title": f"{claim.upper()}.", "body": f"Hello. {claim}, {other}!"}
        notes = notes_for(data, sheet, language=language)
        return [note.quote.casefold() for note in notes if note.source == "claim"]

    before = noted(FactSheet())
    assert len(before) == 3 and all(q in claim.casefold() for q in before[:2]), before
    (left,) = noted(_claims(claim))
    assert other in left


def test_the_brief_can_exclude_the_words_of_an_approved_claim() -> None:
    """One says that it is true, the other that this campaign does not say it."""
    data = {"body": "It is the best bottle in the world."}
    brief = BriefDraft(exclusions=["the best bottle"])
    notes = notes_for(data, _claims("The best bottle in the world"), brief=brief)
    assert [(note.source, note.quote) for note in notes] == [("exclusion", "the best bottle")]


def test_figures_in_a_key_message_are_backed_by_the_brief() -> None:
    """The texts are asked to say it word for word, so it is no unknown figure."""
    brief = BriefDraft(
        product_description="A bottle.",
        key_messages=["20% off until 31 March", "From 29 EUR"],
        goal="Sell 5,000 bottles",
        exclusions=["for 19 EUR"],
    )
    sheet = FactSheet((), brief)
    text = f"20 % off until 31 March, now {EURO}29,00. Not 19 EUR, and not 5,000 bottles."
    assert [finding.quote for finding in sheet.check(text)] == ["19 EUR", "5,000 bottles"]
    known = [(known.label, known.figure.quote) for known in sheet.given]
    assert known == [("key_messages", quote) for quote in ("20%", "31 March", "29 EUR")]


def _properties(text: str, brief: BriefDraft, language: str | None = None) -> list[str]:
    notes = notes_for({"body": text}, FactSheet((), brief), language=language)
    return [note.quote for note in notes if note.source == "property"]


def test_a_property_in_a_key_message_is_backed_by_the_brief() -> None:
    brief = BriefDraft(key_messages=["Free returns", "BPA-free and dishwasher safe"])
    text = "BPA-free, dishwasher-safe and leak-proof."
    assert _properties(text, brief) == ["leak-proof"]
    # What must not be said is no fact.
    assert _properties("It is leak-proof.", BriefDraft(exclusions=["leak-proof"])) == ["leak-proof"]


def test_in_another_language_only_the_shared_words_are_noted() -> None:
    """The brief says "100% cotton", so a note about "100% cotone" would be wrong."""
    brief = BriefDraft(product_description="A towel, 100% cotton.")
    italian = "L'asciugamano \u00e8 100% cotone, morbido e cruelty-free."
    assert _properties(italian, brief, "it-CH") == ["cruelty-free"]
    assert _properties("L'asciugamano \u00e8 100% cotone e si asciuga in fretta.", brief) == []
    assert _properties("The towel is 100% linen.", brief, "en-GB") == ["100% linen"]


# --------------------------------------------------------------------------- #
# Italian figures and dates
# --------------------------------------------------------------------------- #
ITALIAN = FactSheet(
    (),
    BriefDraft(
        product_description="A steel bottle for 29 EUR, 20% off. Rated 4.8/5 by 12,000 customers. "
        "The set is 1,299 EUR."
    ),
    CampaignDates(start=date(2027, 3, 1), end=date(2027, 4, 15)),
)


@pytest.mark.parametrize(
    "text",
    [
        "Costa 29,00 euro.",
        f"Solo 29 {EURO} o {EURO}29,00",
        "Prezzo: 29,00.",
        "Il set costa 1.299,00 euro, cio\u00e8 1.299 euro",
        "Dal 1 marzo 2027",
        "Dal 1\u00b0 marzo 2027, luned\u00ec 1\u00ba marzo",
        "dall'1 marzo al 15 aprile 2027",
        "Il 01/03/2027",
        "Da marzo 2027",
        "Sconto del 20 %, il 20 per cento, il 20 percento",
        "4,8 su 5, 4,8/5, 4,8 stelle su 5",
        "12.000 clienti, 12 mila clienti, 12mila clienti",
    ],
)
def test_an_italian_text_states_known_figures_in_its_own_notation(text: str) -> None:
    assert ITALIAN.check(text) == []


@pytest.mark.parametrize(
    ("text", "quotes"),
    [
        ("Costa 39,00 euro.", ["39,00 euro"]),
        ("Dal 2 marzo al 15 aprile 2027", ["2 marzo"]),
        ("Sconto del 30 per cento, anzi il 30 percento", ["30 per cento", "30 percento"]),
        ("4,9 su 5", ["4,9 su 5"]),
        ("13.000 clienti, 15mila clienti", ["13.000 clienti", "15mila clienti"]),
    ],
)
def test_a_wrong_figure_in_an_italian_text_is_found(text: str, quotes: list[str]) -> None:
    assert [finding.quote for finding in ITALIAN.check(text)] == quotes


# --------------------------------------------------------------------------- #
# The duration and the dates
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("days", "weeks", "agree"),
    [
        (28, 4, True),
        (29, 4, True),  # Monday to Monday
        (31, 4, True),  # "a month"
        (22, 4, True),  # it ends in the fourth week
        (21, 4, False),
        (35, 4, False),
        (1, 1, True),
        (14, 1, False),
        (365, 52, True),
    ],
)
def test_the_dates_and_the_duration_agree_within_a_week(days: int, weeks: int, agree: bool) -> None:
    start = date(2027, 3, 1)
    end = start + timedelta(days=days - 1)
    assert (duration_problem(weeks, start, end) is None) is agree
    # Nothing is said while one of them is open.
    assert duration_problem(None, start, end) is None
    assert duration_problem(weeks, start, None) is duration_problem(weeks, None, end) is None


@pytest.mark.parametrize(
    ("days", "weeks", "cover", "duration"),
    [(45, 4, "6 weeks and 3 days", "4 weeks"), (15, 1, "2 weeks and 1 day", "1 week")],
)
def test_the_two_lengths_are_named(days: int, weeks: int, cover: str, duration: str) -> None:
    start = date(2027, 3, 1)
    assert duration_problem(weeks, start, start + timedelta(days=days - 1)) == (
        f"The campaign dates cover {cover}, but the duration in the brief is {duration}. "
        "New texts follow the brief, not the dates."
    )


# --------------------------------------------------------------------------- #
# In a campaign
# --------------------------------------------------------------------------- #
@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = isolated_settings(
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
    )
    built = Platform(settings, background=False)
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    links = LoginLinks()
    app = create_app(platform.settings, platform=platform, links=links)
    with TestClient(app, headers={"X-CF-Client": "web"}) as test_client:
        link = {"X-CF-Login-Token": links.issue(ME)}
        assert test_client.post("/api/v2/session", headers=link).status_code == 200
        yield test_client


def _json(answer: Any, status: int = 200) -> Any:
    assert answer.status_code == status, answer.text
    return answer.json()


def _campaign(platform: Platform, **options: Any) -> str:
    brief = BriefDraft.model_validate({**BRIEF.model_dump(mode="json"), **options})
    campaign = platform.campaigns.create(ME, name="Summer", workflow="email-sequence", brief=brief)
    return campaign.id


def _email(platform: Platform, campaign_id: str, body: str) -> str:
    """The id of an email text whose first body is ``body``."""
    platform.campaigns.generate(ME, campaign_id, revision=1)
    content = platform.campaigns.view(ME, campaign_id).content
    item = next(text.item for text in content if text.item.name == "email")
    text = platform.campaigns.content(ME, campaign_id, item.id)
    data = copy.deepcopy(text.version.artifact.data)
    data["emails"][0]["body"] = body
    platform.campaigns.edit(ME, campaign_id, item.id, base=text.newest, data=data)
    return item.id


def test_only_a_figure_and_a_field_can_be_marked_as_right(
    client: TestClient, platform: Platform
) -> None:
    """Whether a claim may be made, and what the brief rules out, is not decided at one text."""
    campaign_id = _campaign(platform)
    body = "Hi {name}, the best cheap bottle: save 40% for 39 EUR."
    item = _email(platform, campaign_id, body)
    # No text may be saved with excluded words, but the brief can rule them out later.
    campaign = platform.campaigns.view(ME, campaign_id).campaign
    brief = campaign.brief.model_copy(update={"exclusions": ["cheap"]})
    platform.campaigns.update(ME, campaign_id, revision=campaign.revision, brief=brief)
    url = f"/api/v2/campaigns/{campaign_id}/content/{item}"

    def noted() -> list[tuple[str, str, bool]]:
        notes = _json(client.get(url))["notes"]
        return [(n["source"], n["quote"], n["can_accept"]) for n in notes]

    claims = [("claim", "the best", False), ("exclusion", "cheap", False)]
    assert noted() == [
        ("placeholder", "{name}", True),
        *claims,
        ("claim", "save 40%", False),
        ("figure", "40%", True),
        ("figure", "39 EUR", True),
    ]
    for quote in ("the best", "cheap"):
        _json(client.post(f"{url}/accepted", json={"quote": quote}), 422)
    # Marking the figure in it leaves the claim: that 40% is right does not make it lawful.
    for quote in ("{name}", "save 40%", "39 EUR"):
        _json(client.post(f"{url}/accepted", json={"quote": quote}), 201)
    assert noted() == [*claims, ("claim", "save 40%", False)]


def test_a_new_price_is_put_into_the_key_messages_too(platform: Platform) -> None:
    messages = ["Free returns for 30 days", "Only 29 EUR"]
    campaign_id = _campaign(platform, key_messages=messages)
    price = FactDraft(label="Price", kind=FactKind.PRICE, value="29 EUR")
    fact = platform.facts.add(ME, campaign_id, price)
    price = price.model_copy(update={"value": "35 EUR"})
    fact = platform.facts.update(ME, campaign_id, fact.id, price, revision=1)
    (line,) = platform.facts.view(ME, campaign_id).lines
    assert line.brief is not None
    assert [(p.path, p.quote, p.replacement) for p in line.brief.places] == [
        ("key_messages.1", "29 EUR", "35 EUR")
    ]
    changed = platform.facts.replace_in_brief(
        ME, campaign_id, fact.id, revision=fact.revision, campaign_revision=line.brief.revision
    )
    assert changed.brief.key_messages == ["Free returns for 30 days", "Only 35 EUR"]
    (line,) = platform.facts.view(ME, campaign_id).lines
    assert line.brief is None


def test_a_campaign_says_when_its_dates_and_its_duration_differ(
    client: TestClient, platform: Platform
) -> None:
    url = f"/api/v2/campaigns/{_campaign(platform, duration_weeks=4)}"
    assert _json(client.get(url))["duration_problem"] is None
    dates = {"start": "2027-03-01", "end": "2027-04-11"}
    changed = _json(client.patch(url, json={"revision": 1, "dates": dates}))
    assert changed["duration_problem"].startswith("The campaign dates cover 6 weeks, but")
    # It is said and not corrected, and it is gone with either of them.
    assert (changed["brief"]["duration_weeks"], changed["dates"]) == (4, dates)
    brief = {**changed["brief"], "duration_weeks": 6}
    changed = _json(client.patch(url, json={"revision": 2, "brief": brief}))
    assert changed["duration_problem"] is None and changed["dates"] == dates
