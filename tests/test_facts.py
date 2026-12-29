"""The fact sheet of a campaign: its texts, corrections and marks (ADR-048)."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.activity import ActivityKind
from campaign_forge.domain.campaign import BriefDraft, CampaignDates, VersionOrigin
from campaign_forge.domain.facts import Fact, FactDraft, FactKind
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import ConflictError, InvalidEditError
from campaign_forge.models import MAX_AUDIENCE_LEN
from campaign_forge.providers import FakeProvider
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.campaigns import Content
from campaign_forge.services.facts import OldBrief, OldText

ME = Scope.local()
BRIEF = BriefDraft(
    product_name="EcoSip Reusable Bottle",
    product_description="An insulated bottle for 29 EUR.",
    target_audience="commuters",
    goal="Sell 5,000 bottles",
    tone="fresh, practical",
    channels=["instagram", "email"],
)
PRICE = FactDraft(label="Price", kind=FactKind.PRICE, value="29 EUR")


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
    )
    built = Platform(settings, background=False)  # a run is over when ``generate`` returns
    yield built
    built.close()


@pytest.fixture
def campaign_id(platform: Platform) -> str:
    campaign = platform.campaigns.create(ME, name="Summer", workflow="full-campaign", brief=BRIEF)
    platform.campaigns.generate(ME, campaign.id, revision=1)
    return campaign.id


def _text(platform: Platform, campaign_id: str, name: str) -> Content:
    view = platform.campaigns.view(ME, campaign_id)
    item = next(c.item for c in view.content if c.item.name == name)
    return platform.campaigns.content(ME, campaign_id, item.id)


def _write(platform: Platform, campaign_id: str, name: str, **fields: str) -> Content:
    """Change fields of the first item of a text (an email, an ad), or of the text itself."""
    text = _text(platform, campaign_id, name)
    data = copy.deepcopy(text.version.artifact.data)
    lists = {"email": "emails", "ads": "variants", "social": "posts"}
    target = data[lists[name]][0] if name in lists else data
    target.update(fields)
    return platform.campaigns.edit(ME, campaign_id, text.item.id, base=text.newest, data=data)


def _price(platform: Platform, campaign_id: str, value: str = "35 EUR") -> Fact:
    """A price that was 29 EUR and is now ``value``."""
    fact = platform.facts.add(ME, campaign_id, PRICE)
    draft = PRICE.model_copy(update={"value": value})
    return platform.facts.update(ME, campaign_id, fact.id, draft, revision=1)


def _old(platform: Platform, campaign_id: str) -> tuple[OldText, ...]:
    (line,) = platform.facts.view(ME, campaign_id).lines
    return line.old


def _noted(text: Content, *sources: str) -> list[tuple[str, str]]:
    return [(note.source, note.quote) for note in text.notes() if note.source in sources]


# --------------------------------------------------------------------------- #
# Notes
# --------------------------------------------------------------------------- #
def test_a_generated_campaign_has_no_note_on_figures(platform: Platform, campaign_id: str) -> None:
    """The offline demo invents no number. The gap is in the landing page, not here."""
    view = platform.campaigns.view(ME, campaign_id)
    assert len(view.content) == 6
    for text in view.content:
        assert _noted(text, "figure", "old_value", "property", "placeholder") == []


def test_notes_name_what_is_not_backed_in_the_order_of_the_text(
    platform: Platform, campaign_id: str
) -> None:
    text = _write(
        platform,
        campaign_id,
        "email",
        subject="Only 39 EUR",
        body="Hi {first_name}, the best leak-proof bottle in the world costs 29 EUR and saves 40%.",
    )
    notes = text.notes()
    assert [(n.path, n.source, n.quote) for n in notes] == [
        ("emails.0.subject", "figure", "39 EUR"),
        ("emails.0.body", "placeholder", "{first_name}"),
        ("emails.0.body", "claim", "the best"),
        ("emails.0.body", "property", "leak-proof"),
        ("emails.0.body", "figure", "40%"),
    ]


def test_an_approved_claim_is_not_noted_as_risky(platform: Platform, campaign_id: str) -> None:
    text = _write(platform, campaign_id, "copy", tagline="The best bottle in the world.")
    assert [n.source for n in text.notes()] == ["claim"]
    claim = FactDraft(label="Award", kind=FactKind.CLAIM, value="The best bottle in the world")
    platform.facts.add(ME, campaign_id, claim)
    assert _text(platform, campaign_id, "copy").notes() == []


def test_the_plan_is_not_compared_with_the_fact_sheet(platform: Platform, campaign_id: str) -> None:
    """Its targets are goals, and nobody outside reads it."""
    plan = _text(platform, campaign_id, "plan")
    data = {**plan.version.artifact.data, "objectives": ["Sell 12,000 units with [Partner]"]}
    edited = platform.campaigns.edit(ME, campaign_id, plan.item.id, base=1, data=data)
    assert edited.notes() == []


# --------------------------------------------------------------------------- #
# The sheet
# --------------------------------------------------------------------------- #
def test_the_brief_and_the_dates_are_shown_as_facts(platform: Platform, campaign_id: str) -> None:
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.update(
        ME,
        campaign_id,
        revision=revision,
        dates=CampaignDates.model_validate({"start": "2027-03-01"}),
    )
    view = platform.facts.view(ME, campaign_id)
    shown = [(g.known.origin, g.known.label, g.known.figure.quote) for g in view.given]
    assert shown == [
        ("brief", "product_description", "29 EUR"),
        ("dates", "start", "1 March 2027"),
    ]
    assert [g.replaced_by for g in view.given] == [None, None]
    fact = platform.facts.add(
        ME, campaign_id, PRICE.model_copy(update={"value": "35 EUR"}), replaces="29 EUR"
    )
    price, start = platform.facts.view(ME, campaign_id).given
    assert (price.replaced_by, start.replaced_by) == (fact, None)
    # What the fact sheet says itself is not said twice.
    draft = PRICE.model_copy(update={"value": "29,00 EUR"})
    platform.facts.update(ME, campaign_id, fact.id, draft, revision=1)
    assert [g.known.origin for g in platform.facts.view(ME, campaign_id).given] == ["dates"]


def test_a_value_that_cannot_be_read_is_refused(platform: Platform, campaign_id: str) -> None:
    with pytest.raises(InvalidEditError) as refused:
        platform.facts.add(ME, campaign_id, PRICE.model_copy(update={"value": "29"}))
    assert refused.value.problems == ["value: Write one price with its currency, such as 29 EUR."]
    with pytest.raises(InvalidEditError, match="replaces: Write one price"):
        platform.facts.add(ME, campaign_id, PRICE, replaces="cheap")
    fact = platform.facts.add(ME, campaign_id, PRICE)
    with pytest.raises(InvalidEditError, match="value: Write one price"):
        platform.facts.update(
            ME, campaign_id, fact.id, PRICE.model_copy(update={"value": "x"}), revision=1
        )
    platform.facts.remove(ME, campaign_id, fact.id, revision=1)
    assert platform.facts.view(ME, campaign_id).lines == ()


# --------------------------------------------------------------------------- #
# Replacing an old value
# --------------------------------------------------------------------------- #
def test_a_new_price_lists_every_old_text_and_replaces_it_without_a_model(
    platform: Platform, campaign_id: str
) -> None:
    _write(platform, campaign_id, "email", body="Yours for 29 EUR.")
    _write(platform, campaign_id, "ads", primary_text="Only \u20ac29,00 today.")
    calls = platform.runs.record(_run_id(platform, campaign_id), scope=ME)
    assert calls is not None
    fact = _price(platform, campaign_id)
    ads, email = _old(platform, campaign_id)
    assert (ads.title, email.title) == ("Ads", "Email sequence")
    assert [(p.path, p.quote, p.replacement) for p in email.places] == [
        ("emails.0.body", "29 EUR", "35 EUR")
    ]
    assert [(p.path, p.quote, p.replacement) for p in ads.places] == [
        ("variants.0.primary_text", "\u20ac29,00", "\u20ac35,00")
    ]
    assert _noted(_text(platform, campaign_id, "email"), "old_value") == [("old_value", "29 EUR")]

    for old in (ads, email):
        replaced = platform.facts.replace(
            ME, campaign_id, fact.id, revision=2, item_id=old.item_id, base=old.version
        )
        assert replaced.version.number == old.version + 1
        assert replaced.version.origin is VersionOrigin.CORRECTED
        assert replaced.version.artifact.produced_by.agent_id == "human"
    assert _text(platform, campaign_id, "email").version.note == "Price: 29 EUR is now 35 EUR"
    assert _old(platform, campaign_id) == ()
    assert _noted(_text(platform, campaign_id, "ads"), "old_value", "figure") == []
    # The old version is still there, and it is as old as before.
    version = platform.campaigns.content(ME, campaign_id, email.item_id, email.version)
    assert _noted(version, "old_value") == [("old_value", "29 EUR")]
    after = platform.runs.record(_run_id(platform, campaign_id), scope=ME)
    assert after is not None and after.llm_calls == calls.llm_calls


def _run_id(platform: Platform, campaign_id: str) -> str:
    run = platform.campaigns.view(ME, campaign_id).run
    assert run is not None
    return run.run.run_id


def test_a_text_that_was_edited_meanwhile_is_not_overwritten(
    platform: Platform, campaign_id: str
) -> None:
    _write(platform, campaign_id, "email", body="Yours for 29 EUR.")
    fact = _price(platform, campaign_id)
    (old,) = _old(platform, campaign_id)
    _write(platform, campaign_id, "email", body="Yours for 29 EUR, and it is blue.")

    def replace(revision: int, base: int) -> Content:
        return platform.facts.replace(
            ME, campaign_id, fact.id, revision=revision, item_id=old.item_id, base=base
        )

    with pytest.raises(ConflictError, match="was saved after you opened version 2"):
        replace(2, old.version)
    with pytest.raises(ConflictError, match="'Price' was changed.*Nothing was replaced"):
        replace(1, old.version + 1)
    assert "29 EUR" in str(_text(platform, campaign_id, "email").version.artifact.data)
    replace(2, old.version + 1)
    with pytest.raises(ConflictError, match="no older value of 'Price'"):
        replace(2, old.version + 2)


def test_a_value_that_does_not_fit_the_text_changes_nothing(
    platform: Platform, campaign_id: str
) -> None:
    subject = ("Yours for 29 EUR " + "x" * 200)[:150]
    before = _write(platform, campaign_id, "email", subject=subject)
    fact = _price(platform, campaign_id, value="1,350.50 EUR")
    with pytest.raises(InvalidEditError, match="subject"):
        platform.facts.replace(
            ME, campaign_id, fact.id, revision=2, item_id=before.item.id, base=before.newest
        )
    assert _text(platform, campaign_id, "email").newest == before.newest


def _old_brief(platform: Platform, campaign_id: str) -> OldBrief | None:
    (line,) = platform.facts.view(ME, campaign_id).lines
    return line.brief


def test_the_brief_gets_the_new_price_too(platform: Platform, campaign_id: str) -> None:
    """A new run reads the brief, so an old price there would come back into every text."""
    email = _write(platform, campaign_id, "email", body="Yours for 29 EUR.")
    fact = _price(platform, campaign_id)
    old = _old_brief(platform, campaign_id)
    before = platform.campaigns.view(ME, campaign_id).campaign
    assert old is not None and old.revision == before.revision
    assert [(p.path, p.before, p.quote, p.replacement) for p in old.places] == [
        ("product_description", "An insulated bottle for ", "29 EUR", "35 EUR")
    ]
    changed = platform.facts.replace_in_brief(
        ME, campaign_id, fact.id, revision=2, campaign_revision=old.revision
    )
    assert changed.revision == before.revision + 1
    assert changed.brief == before.brief.model_copy(
        update={"product_description": before.brief.product_description.replace("29", "35")}
    )
    assert _old_brief(platform, campaign_id) is None
    assert platform.facts.view(ME, campaign_id).given == ()
    entries, _ = platform.reviews.activity(ME, campaign_id, limit=1)
    assert [(entry.kind, entry.fields) for entry in entries] == [
        (ActivityKind.BRIEF_CHANGED, ("product_description",))
    ]
    # The text was not touched, and it was written from another brief: also after the new price
    # is in it. Only a person can say that it fits this one.
    (left,) = _old(platform, campaign_id)
    corrected = platform.facts.replace(
        ME, campaign_id, fact.id, revision=2, item_id=email.item.id, base=left.version
    )
    assert corrected.outdated
    approved = platform.launch.approve(ME, campaign_id, email.item.id, version=corrected.newest)
    assert not approved.outdated


def test_a_brief_that_changed_meanwhile_is_not_overwritten(
    platform: Platform, campaign_id: str
) -> None:
    fact = _price(platform, campaign_id)
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    goal = BRIEF.model_copy(update={"goal": "Sell at 29 EUR"})
    platform.campaigns.update(ME, campaign_id, revision=revision, brief=goal)

    def replace(fact_revision: int, campaign_revision: int) -> None:
        platform.facts.replace_in_brief(
            ME,
            campaign_id,
            fact.id,
            revision=fact_revision,
            campaign_revision=campaign_revision,
        )

    with pytest.raises(ConflictError, match="revision"):
        replace(2, revision)
    with pytest.raises(ConflictError, match="'Price' was changed.*Nothing was replaced"):
        replace(1, revision + 1)
    assert platform.campaigns.view(ME, campaign_id).campaign.brief == goal
    replace(2, revision + 1)
    # What people should do is not what is sold, so the goal is left alone.
    assert platform.campaigns.view(ME, campaign_id).campaign.brief.goal == "Sell at 29 EUR"
    with pytest.raises(ConflictError, match="The brief has no older value of 'Price'"):
        replace(2, revision + 2)


def test_a_value_that_does_not_fit_the_brief_changes_nothing(
    platform: Platform, campaign_id: str
) -> None:
    fact = _price(platform, campaign_id, value="1,350.50 EUR")
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    audience = ("People with 29 EUR " + "x" * MAX_AUDIENCE_LEN)[:MAX_AUDIENCE_LEN]
    full = BRIEF.model_copy(update={"target_audience": audience})
    platform.campaigns.update(ME, campaign_id, revision=revision, brief=full)
    with pytest.raises(InvalidEditError) as refused:
        platform.facts.replace_in_brief(
            ME, campaign_id, fact.id, revision=2, campaign_revision=revision + 1
        )
    (problem,) = refused.value.fields
    assert (problem.path, "at most 2000" in problem.message) == ("target_audience", True)
    assert platform.campaigns.view(ME, campaign_id).campaign.brief == full


# --------------------------------------------------------------------------- #
# Facts and the next run
# --------------------------------------------------------------------------- #
def _watch(platform: Platform) -> list[str]:
    """The prompts from now on. The core copy says the price that it reads in its prompt."""
    prompts: list[str] = []

    def respond(request: Any) -> str:
        prompt = "\n".join(message.content for message in request.messages)
        prompts.append(prompt)
        text = offline_responder(request)
        if request.metadata["agent"] != "copywriter":
            return text
        price = re.search(r"\d+ EUR", prompt)
        return json.dumps({**json.loads(text), "tagline": f"Yours for {price and price[0]}."})

    platform.engine.router.add_provider("fake", FakeProvider(respond))
    return prompts


def _run(platform: Platform, campaign_id: str, **options: Any) -> set[str]:
    """Generate, and return the steps that ran and were not taken over."""
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.generate(ME, campaign_id, revision=revision, **options)
    run = platform.campaigns.view(ME, campaign_id).run
    assert run is not None and run.record is not None
    return {step.step_id for step in run.record.steps.values() if step.attempts}


def test_a_run_learns_a_new_price_from_the_brief_and_writes_what_depends_on_it(
    platform: Platform, campaign_id: str
) -> None:
    prompts = _watch(platform)
    everything = _run(platform, campaign_id, fresh=True)
    fact = _price(platform, campaign_id)
    # No agent reads the fact sheet, so a changed fact alone gives a run nothing new to write.
    # The old text is not passed off as current: it is listed, noted and open before a launch.
    assert platform.campaigns.plan(ME, campaign_id).up_to_date
    (old,) = _old(platform, campaign_id)
    copy = _text(platform, campaign_id, "copy")
    assert old.item_id == copy.item.id
    assert _noted(copy, "old_value") == [("old_value", "29 EUR")]
    check = platform.launch.view(ME, campaign_id).check
    assert check is not None
    (prices,) = (rule for rule in check.rules if rule.id == "prices")
    assert [(f.text_id, f.quote) for f in prices.findings] == [(copy.item.id, "29 EUR")]
    # The brief is what a run reads. Its description is behind every step of this campaign.
    before = _old_brief(platform, campaign_id)
    assert before is not None
    platform.facts.replace_in_brief(
        ME, campaign_id, fact.id, revision=2, campaign_revision=before.revision
    )
    prompts.clear()
    assert _run(platform, campaign_id) == everything
    assert prompts and not any("29 EUR" in prompt for prompt in prompts)
    copy = _text(platform, campaign_id, "copy")
    assert copy.version.artifact.data["tagline"] == "Yours for 35 EUR."
    assert not copy.outdated and _old(platform, campaign_id) == ()
    assert platform.campaigns.plan(ME, campaign_id).up_to_date


def test_a_text_that_was_corrected_is_what_the_next_run_reads(
    platform: Platform, campaign_id: str
) -> None:
    prompts = _watch(platform)
    _run(platform, campaign_id, fresh=True)
    fact = _price(platform, campaign_id)
    (old,) = _old(platform, campaign_id)
    platform.facts.replace(
        ME, campaign_id, fact.id, revision=2, item_id=old.item_id, base=old.version
    )
    prompts.clear()
    # The copy is taken over as it was corrected, and the steps that read it run again.
    assert _run(platform, campaign_id) == {"ads", "social", "email", "visuals", "report"}
    assert any("Yours for 35 EUR." in prompt for prompt in prompts)
    assert not any("Yours for 29 EUR." in prompt for prompt in prompts)


def test_facts_and_dates_are_not_sent_to_a_model(platform: Platform, campaign_id: str) -> None:
    """An agent that reads them would have to declare them, or a run would keep old texts."""
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    dates = CampaignDates(start=date(2031, 3, 1), end=date(2031, 3, 14))
    platform.campaigns.update(ME, campaign_id, revision=revision, dates=dates)
    warranty = FactDraft(label="Warranty", kind=FactKind.CLAIM, value="Repaired for 77 years")
    platform.facts.add(ME, campaign_id, warranty)
    assert platform.campaigns.plan(ME, campaign_id).up_to_date
    prompts = _watch(platform)
    _run(platform, campaign_id, fresh=True)
    assert prompts and not any("2031" in p or "77 years" in p for p in prompts)


# --------------------------------------------------------------------------- #
# Marking a note as right
# --------------------------------------------------------------------------- #
def test_a_figure_is_right_in_one_text_and_a_field_in_all(
    platform: Platform, campaign_id: str
) -> None:
    for name, field in (("email", "body"), ("ads", "primary_text")):
        _write(platform, campaign_id, name, **{field: "Hi {name}, 39,00 EUR or 39 EUR."})
    email = _text(platform, campaign_id, "email")
    gaps = ("figure", "placeholder")
    assert len(_noted(email, *gaps)) == 3
    accepted = platform.facts.accept(ME, campaign_id, email.item.id, "39 EUR")
    assert _noted(accepted, *gaps) == [("placeholder", "{name}")]
    accepted = platform.facts.accept(ME, campaign_id, email.item.id, "{name}")
    assert _noted(accepted, *gaps) == []
    assert _noted(_text(platform, campaign_id, "ads"), *gaps) == [
        ("figure", "39,00 EUR"),
        ("figure", "39 EUR"),
    ]
    # It holds for the next version too, until it is taken back.
    again = _write(platform, campaign_id, "email", subject="News")
    assert _noted(again, *gaps) == []
    price, field_note = again.review.accepted_in(again.item)
    undone = platform.facts.undo(ME, campaign_id, again.item.id, price.id)
    assert len(_noted(undone, *gaps)) == 2
    assert field_note.item_id is None


def test_a_property_is_right_in_one_text_or_as_a_fact_in_all(
    platform: Platform, campaign_id: str
) -> None:
    for name in ("email", "ads"):
        _write(platform, campaign_id, name, call_to_action="Get it, 100% leak-proof")
    email = _text(platform, campaign_id, "email")
    noted = [("property", "100% leak-proof")]
    assert _noted(email, "property", "figure") == noted
    marked = platform.facts.accept(ME, campaign_id, email.item.id, "100% leak-proof")
    assert _noted(marked, "property", "figure") == []
    assert _noted(_text(platform, campaign_id, "ads"), "property") == noted
    (mark,) = marked.review.accepted_in(marked.item)
    assert mark.item_id == email.item.id
    undone = platform.facts.undo(ME, campaign_id, email.item.id, mark.id)
    assert _noted(undone, "property") == noted
    claim = FactDraft(label="Lid", kind=FactKind.CLAIM, value="Leak-proof in a test of 2026")
    platform.facts.add(ME, campaign_id, claim)
    for name in ("email", "ads"):
        assert _noted(_text(platform, campaign_id, name), "property") == []


@pytest.mark.parametrize("quote", ["the best", "TBD", "39 EUR and 49 EUR", "waterproof, certified"])
def test_only_what_a_note_offers_can_be_marked(
    platform: Platform, campaign_id: str, quote: str
) -> None:
    text = _text(platform, campaign_id, "email")
    with pytest.raises(InvalidEditError, match="no figure, no absolute property and no field"):
        platform.facts.accept(ME, campaign_id, text.item.id, quote)


def test_a_figure_that_is_marked_as_right_is_not_replaced(
    platform: Platform, campaign_id: str
) -> None:
    text = _write(platform, campaign_id, "email", body="It was 29 EUR last year.")
    fact = _price(platform, campaign_id)
    platform.facts.accept(ME, campaign_id, text.item.id, "29 EUR")
    assert _old(platform, campaign_id) == ()
    with pytest.raises(ConflictError):
        platform.facts.replace(
            ME, campaign_id, fact.id, revision=2, item_id=text.item.id, base=text.newest
        )


def test_an_older_quantity_can_be_meant_and_older_words_cannot(
    platform: Platform, campaign_id: str
) -> None:
    text = _write(platform, campaign_id, "email", body="Once 24 hours. Tested by nobody.")
    for draft, old in (
        (FactDraft(label="Cold", kind=FactKind.NUMBER, value="36 hours"), "24 hours"),
        (FactDraft(label="Tests", kind=FactKind.CLAIM, value="Tested by us"), "Tested by nobody"),
    ):
        platform.facts.add(ME, campaign_id, draft, replaces=old)
    text = _text(platform, campaign_id, "email")
    notes = [(note.quote, note.can_accept) for note in text.notes() if note.source == "old_value"]
    assert notes == [("24 hours", True), ("Tested by nobody", False)]
    marked = platform.facts.accept(ME, campaign_id, text.item.id, "24 hours")
    assert _noted(marked, "old_value") == [("old_value", "Tested by nobody")]


# --------------------------------------------------------------------------- #
# Over HTTP
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    links = LoginLinks()
    app = create_app(platform.settings, platform=platform, links=links)
    with TestClient(app, headers={"X-CF-Client": "web"}) as test_client:
        link = {"X-CF-Login-Token": links.issue(ME)}
        assert test_client.post("/api/v2/session", headers=link).status_code == 200
        yield test_client


def _json(answer: Any, status: int = 200) -> dict[str, Any]:
    assert answer.status_code == status, answer.text
    return dict(answer.json())


def test_the_fact_sheet_over_http(client: TestClient, platform: Platform, campaign_id: str) -> None:
    text = _write(platform, campaign_id, "email", body="Yours for 29 EUR.")
    url = f"/api/v2/campaigns/{campaign_id}/facts"
    price = {"label": "Price", "kind": "price", "value": "35 EUR", "source": "Shop"}
    sheet = _json(client.post(url, json={**price, "replaces": "29 EUR"}), 201)
    (fact,) = sheet["facts"]
    assert (fact["value"], fact["former"], fact["revision"]) == ("35 EUR", ["29 EUR"], 1)
    assert sheet["given"] == [
        {
            "source": "brief",
            "field": "product_description",
            "kind": "price",
            "value": "29 EUR",
            "replaced_by": fact["id"],
        }
    ]
    (old,) = fact["old_texts"]
    assert (old["content_id"], old["title"], old["version"]) == (
        text.item.id,
        "Email sequence",
        text.newest,
    )
    (place,) = fact["old_brief"]["places"]
    assert (place["path"], place["replacement"]) == ("product_description", "35 EUR")
    assert old["places"] == [
        {
            "path": "emails.0.body",
            "before": "Yours for ",
            "quote": "29 EUR",
            "after": ".",
            "replacement": "35 EUR",
        }
    ]
    body = {"revision": 1, "content_id": text.item.id, "base_version": text.newest}
    content = _json(client.post(f"{url}/{fact['id']}/replace", json=body), 201)
    assert content["version"]["origin"] == "corrected"
    assert content["data"]["emails"][0]["body"] == "Yours for 35 EUR."
    error = _json(client.post(f"{url}/{fact['id']}/replace", json=body), 409)["error"]
    assert error["type"] == "conflict"
    in_brief = {"revision": 1, "campaign_revision": fact["old_brief"]["revision"]}
    campaign = _json(client.post(f"{url}/{fact['id']}/replace-in-brief", json=in_brief))
    assert "35 EUR" in campaign["brief"]["product_description"]
    assert campaign["revision"] == fact["old_brief"]["revision"] + 1
    assert all(text["outdated"] for text in campaign["content"])
    _json(client.post(f"{url}/{fact['id']}/replace-in-brief", json=in_brief), 409)
    assert _json(client.get(url))["facts"][0]["old_brief"] is None
    # Change it, with the rules of every other change.
    put = {**price, "value": "39"}
    refused = _json(client.put(f"{url}/{fact['id']}", json={**put, "revision": 1}), 422)
    assert refused["error"]["details"] == [
        "value: Write one price with its currency, such as 29 EUR."
    ]
    put["value"] = "39 EUR"
    changed = _json(client.put(f"{url}/{fact['id']}", json={**put, "revision": 1}))
    assert changed["facts"][0]["former"] == ["35 EUR", "29 EUR"]
    _json(client.put(f"{url}/{fact['id']}", json={**put, "revision": 1}), 409)
    _json(client.delete(f"{url}/{fact['id']}", params={"revision": 1}), 409)
    assert _json(client.delete(f"{url}/{fact['id']}", params={"revision": 2}))["facts"] == []
    assert _json(client.get(url))["facts"] == []
    _json(client.delete(f"{url}/{fact['id']}", params={"revision": 2}), 404)


def test_a_draft_is_compared_with_the_fact_sheet_and_the_marks(
    client: TestClient, platform: Platform, campaign_id: str
) -> None:
    """What is typed gets the notes that the saved text would get."""
    _price(platform, campaign_id)
    text = _text(platform, campaign_id, "email")
    url = f"/api/v2/campaigns/{campaign_id}/content/{text.item.id}"
    data = copy.deepcopy(text.version.artifact.data)
    data["emails"][0]["body"] = "Hi {name}, 29 EUR before, now 35 EUR and 40% off."

    def noted() -> list[tuple[str, str]]:
        notes = _json(client.post(f"{url}/check", json={"data": data}))["notes"]
        return [(n["source"], n["quote"]) for n in notes if n["path"] == "emails.0.body"]

    # The price reduction is one question, and where the figure comes from is another.
    off = [("claim", "40% off"), ("figure", "40%")]
    assert noted() == [("placeholder", "{name}"), ("old_value", "29 EUR"), *off]
    for quote in ("{name}", "29 EUR"):  # also words that no saved version has
        _json(client.post(f"{url}/accepted", json={"quote": quote}), 201)
    assert noted() == off


def test_marks_over_http(client: TestClient, platform: Platform, campaign_id: str) -> None:
    text = _write(platform, campaign_id, "email", body="Hi {name}, now 39 EUR.")
    url = f"/api/v2/campaigns/{campaign_id}/content/{text.item.id}"
    notes = [n for n in _json(client.get(url))["notes"] if n["can_accept"]]
    assert [note["quote"] for note in notes] == ["{name}", "39 EUR"]
    for note in notes:
        content = _json(client.post(f"{url}/accepted", json={"quote": note["quote"]}), 201)
    assert [n for n in content["notes"] if n["can_accept"]] == []
    marks = [(mark["quote"], mark["everywhere"]) for mark in content["accepted"]]
    assert marks == [("{name}", True), ("39 EUR", False)]
    undone = _json(client.delete(f"{url}/accepted/{content['accepted'][0]['id']}"))
    assert [mark["quote"] for mark in undone["accepted"]] == ["39 EUR"]
    _json(client.delete(f"{url}/accepted/{content['accepted'][0]['id']}"), 404)
    _json(client.post(f"{url}/accepted", json={"quote": "hello"}), 422)
