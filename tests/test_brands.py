"""Brand profiles behind the web app, and the campaigns that follow one (ADR-055)."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.brand import BrandProfile, Disclaimer
from campaign_forge.domain.campaign import BriefDraft, Campaign
from campaign_forge.evaluation.launch import LaunchRule
from campaign_forge.exceptions import (
    ConfigurationError,
    ConflictError,
    InvalidEditError,
    MemoryNotFoundError,
    MemoryStoreError,
    NotFoundError,
)
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.memory import sqlite as sqlite_module
from campaign_forge.services import Platform
from campaign_forge.services.campaigns import Content

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
BRIEF = BriefDraft(
    product_name="EcoSip Reusable Bottle",
    product_description="An insulated bottle that keeps drinks cold for 24 hours.",
    target_audience="commuters who drink cold water all day",
    goal="drive summer sales",
    tone="fresh, practical",
    channels=["instagram", "email"],
)
BRAND = BrandProfile(
    name="EcoSip",
    voice="Plain, warm and practical.",
    tone_words=["warm", "plain"],
    preferred_terms=["every day"],
    banned_terms=["cheap", "game changing"],
)


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
@pytest.fixture
def memory() -> Iterator[SqliteMemoryStore]:
    with contextlib.closing(SqliteMemoryStore()) as store:
        yield store


def test_a_renamed_brand_keeps_its_key(memory: SqliteMemoryStore) -> None:
    first = memory.create_brand(ME, BRAND)
    assert (first.id, first.profile) == ("ecosip", BRAND)
    renamed = BRAND.model_copy(update={"name": "Nordlys"})
    changed = memory.change_brand(ME, first.id, renamed, base=BRAND.fingerprint())
    assert (changed.id, changed.profile.name) == ("ecosip", "Nordlys")
    # The command line and the Streamlit app find it by its new name.
    assert memory.get_brand(ME, "nordlys") == renamed
    # A new brand with the old name gets a key of its own.
    again = memory.create_brand(ME, BRAND)
    assert again.id not in ("ecosip", "nordlys")
    assert [b.profile.name for b in memory.stored_brands(ME)] == ["EcoSip", "Nordlys"]
    assert memory.stored_brand(ME, "ecosip").profile == renamed
    memory.remove_brand(ME, "ecosip")
    assert [b.id for b in memory.stored_brands(ME)] == [again.id]


def test_a_brand_name_is_taken_once(memory: SqliteMemoryStore) -> None:
    one = memory.create_brand(ME, BRAND)
    two = memory.create_brand(ME, BRAND.model_copy(update={"name": "Nordlys"}))
    with pytest.raises(ConflictError, match="'EcoSip' already"):
        memory.create_brand(ME, BRAND.model_copy(update={"name": "ecosip"}))
    with pytest.raises(ConflictError, match="'EcoSip' already"):
        clash = two.profile.model_copy(update={"name": "ECOSIP"})
        memory.change_brand(ME, two.id, clash, base=two.profile.fingerprint())
    # Its own name in another case is no clash.
    upper = BRAND.model_copy(update={"name": "ECOSIP"})
    assert memory.change_brand(ME, one.id, upper, base=BRAND.fingerprint()).id == one.id


def test_a_brand_that_changed_meanwhile_is_not_overwritten(memory: SqliteMemoryStore) -> None:
    stored = memory.create_brand(ME, BRAND)
    # The command line saves by name, without knowing of versions.
    memory.save_brand(ME, BRAND.model_copy(update={"voice": "Loud."}))
    mine = BRAND.model_copy(update={"voice": "Quiet."})
    with pytest.raises(ConflictError, match="not saved"):
        memory.change_brand(ME, stored.id, mine, base=BRAND.fingerprint())
    assert memory.get_brand(ME, "EcoSip").voice == "Loud."
    with pytest.raises(MemoryNotFoundError):
        memory.change_brand(ME, "lost", mine, base=BRAND.fingerprint())


def test_of_two_changes_at_once_one_is_refused(tmp_path: Path) -> None:
    with contextlib.closing(SqliteMemoryStore(tmp_path / "m.db")) as first:
        first.create_brand(ME, BRAND)
        start = threading.Barrier(6)
        results: list[str] = []

        def change(number: int) -> None:
            with contextlib.closing(SqliteMemoryStore(tmp_path / "m.db")) as store:
                start.wait()
                try:
                    mine = BRAND.model_copy(update={"voice": f"Voice {number}."})
                    store.change_brand(ME, "ecosip", mine, base=BRAND.fingerprint())
                    results.append(mine.voice)
                except ConflictError:
                    results.append("refused")

        threads = [threading.Thread(target=change, args=(n,)) for n in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert results.count("refused") == 5
        (saved,) = set(results) - {"refused"}
        assert first.get_brand(ME, "EcoSip").voice == saved


def test_the_limit_and_the_scope_hold_for_the_keyed_methods(
    memory: SqliteMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite_module, "MAX_BRANDS_PER_SCOPE", 1)
    stored = memory.create_brand(ME, BRAND)
    with pytest.raises(MemoryStoreError, match="limit"):
        memory.create_brand(ME, BRAND.model_copy(update={"name": "Nordlys"}))
    assert memory.stored_brands(OTHER) == []
    for attempt in (
        lambda: memory.stored_brand(OTHER, stored.id),
        lambda: memory.change_brand(OTHER, stored.id, BRAND, base=BRAND.fingerprint()),
        lambda: memory.remove_brand(OTHER, stored.id),
    ):
        with pytest.raises(NotFoundError):
            attempt()
    assert memory.create_brand(OTHER, BRAND).id == stored.id  # each scope has its own keys
    assert memory.stored_brand(ME, stored.id) == stored


def test_the_fingerprint_is_about_the_content(memory: SqliteMemoryStore) -> None:
    stored = memory.create_brand(ME, BRAND).profile
    assert stored.fingerprint() == BRAND.fingerprint()
    # A field that is not used counts as absent, also when it is written out.
    assert BrandProfile.model_validate(BRAND.model_dump()).fingerprint() == BRAND.fingerprint()
    sentence = Disclaimer(text="Hand wash only.")
    changed = BRAND.model_copy(update={"disclaimers": [sentence]})
    assert changed.fingerprint() != BRAND.fingerprint()


# --------------------------------------------------------------------------- #
# A campaign with a brand
# --------------------------------------------------------------------------- #
@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
        )
    )
    yield built
    built.close()


def _campaign(platform: Platform, workflow: str = "email-sequence", **body: Any) -> Campaign:
    return platform.campaigns.create(ME, name="Summer", workflow=workflow, brief=BRIEF, **body)


def _generate(platform: Platform, campaign_id: str) -> int:
    """Generate, and return how many calls the plan expected."""
    plan = platform.campaigns.plan(ME, campaign_id)
    revision = platform.campaigns.view(ME, campaign_id).campaign.revision
    platform.campaigns.generate(ME, campaign_id, revision=revision)
    assert platform.runs.wait(30)
    return plan.expected_calls


def _email(platform: Platform, campaign_id: str) -> Content:
    view = platform.campaigns.view(ME, campaign_id)
    (email,) = (c for c in view.content if c.item.name == "email")
    return email


@pytest.mark.parametrize("workflow", ["full-campaign", "email-sequence", "landing-page"])
def test_the_plan_counts_the_calls_of_a_campaign_with_a_brand(
    platform: Platform, workflow: str
) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    plain = _campaign(platform, workflow)
    without = platform.campaigns.plan(ME, plain.id)
    campaign = _campaign(platform, workflow, brand_id=brand.id)
    plan = platform.campaigns.plan(ME, campaign.id)
    ran = {step.id for step in plan.steps if step.status == "runs"}
    extra = ran - {step.id for step in without.steps if step.status == "runs"}
    assert extra == ({"brand_check"} if workflow == "full-campaign" else set())
    assert plan.expected_calls == without.expected_calls + len(extra)
    expected = _generate(platform, campaign.id)
    state = platform.campaigns.state(ME, campaign.id)
    assert state is not None and state.record is not None
    assert state.status == "completed"
    assert state.record.llm_calls == expected == plan.expected_calls
    assert state.record.inputs["brand"].data["name"] == "EcoSip"


def test_a_term_that_the_demo_would_write_is_no_expected_call(platform: Platform) -> None:
    plain = platform.campaigns.plan(ME, _campaign(platform).id)
    everywhere = BRAND.model_copy(update={"banned_terms": ["bottle", "you"]})
    brand = platform.brands.create(ME, everywhere).brand
    plan = platform.campaigns.plan(ME, _campaign(platform, brand_id=brand.id).id)
    assert plan.expected_calls == plain.expected_calls


def test_a_banned_term_is_noted_at_its_exact_words(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform, brand_id=brand.id)
    _generate(platform, campaign.id)
    email = _email(platform, campaign.id)
    assert email.notes() == []
    data = email.version.artifact.data
    data["emails"][0]["subject"] = "Cheap, but not CHEAP and never cheaper"
    data["emails"][1]["body"] = "A Game Changing bottle. The best, and guaranteed cheap."
    draft = platform.campaigns.check(ME, campaign.id, email.item.id, data)
    edited = platform.campaigns.edit(ME, campaign.id, email.item.id, base=1, data=data)
    assert list(draft.notes) == edited.notes()  # the same while it is still being written
    notes = [(n.source, n.path, n.quote) for n in edited.notes()]
    assert notes == [
        ("brand", "emails.0.subject", "Cheap"),
        ("brand", "emails.0.subject", "CHEAP"),
        ("brand", "emails.1.body", "Game Changing"),
        ("claim", "emails.1.body", "The best"),
        ("claim", "emails.1.body", "guaranteed"),
        ("brand", "emails.1.body", "cheap"),
    ]
    assert edited.notes()[0].message == 'EcoSip never uses "cheap".'
    # Another brand has other words, and without a brand there are none.
    now = platform.campaigns.view(ME, campaign.id).campaign
    platform.campaigns.update(ME, campaign.id, revision=now.revision, brand_id=None)
    assert {n.source for n in _email(platform, campaign.id).notes()} == {"claim"}


def test_a_changed_brand_marks_the_texts_like_a_changed_brief(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform, brand_id=brand.id)
    _generate(platform, campaign.id)
    assert _email(platform, campaign.id).outdated_by == ()
    assert platform.manager.attention(ME) == []

    louder = BRAND.model_copy(update={"voice": "Loud."})
    platform.brands.change(ME, brand.id, louder, base=BRAND.fingerprint())
    assert _email(platform, campaign.id).outdated_by == ("brand",)
    ((line,), _) = platform.campaigns.page(ME, limit=10)
    assert line.outdated == line.items == 2
    (entry,) = platform.manager.attention(ME)
    assert (entry.reason, entry.outdated) == ("outdated", 2)

    brief = BRIEF.model_copy(update={"goal": "Sell more"})
    platform.campaigns.update(ME, campaign.id, revision=1, brief=brief)
    assert _email(platform, campaign.id).outdated_by == ("brief", "brand")
    # Back to what the texts were written from: nothing is outdated any more.
    platform.brands.change(ME, brand.id, BRAND, base=louder.fingerprint())
    platform.campaigns.update(ME, campaign.id, revision=2, brief=BRIEF)
    assert not _email(platform, campaign.id).outdated


def test_an_approval_is_for_the_brand_too(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform, brand_id=brand.id)
    _generate(platform, campaign.id)
    email = _email(platform, campaign.id)
    platform.brands.ban_term(ME, brand.id, "free")
    assert _email(platform, campaign.id).outdated_by == ("brand",)
    platform.launch.approve(ME, campaign.id, email.item.id, version=1)
    approved = _email(platform, campaign.id)
    assert approved.approval is not None and not approved.outdated
    ((line,), _) = platform.campaigns.page(ME, limit=10)
    assert (line.items, line.outdated) == (2, 1)

    # What counts from now on is what has changed since the approval.
    revision = platform.campaigns.view(ME, campaign.id).campaign.revision
    brief = BRIEF.model_copy(update={"goal": "Sell more"})
    platform.campaigns.update(ME, campaign.id, revision=revision, brief=brief)
    assert _email(platform, campaign.id).outdated_by == ("brief",)
    platform.brands.ban_term(ME, brand.id, "best")
    assert _email(platform, campaign.id).outdated_by == ("brief", "brand")


def test_the_launch_check_has_the_rules_of_the_brand(platform: Platform) -> None:
    def rule(campaign_id: str) -> LaunchRule | None:
        check = platform.launch.view(ME, campaign_id).check
        assert check is not None
        return next((rule for rule in check.rules if rule.id == "brand"), None)

    plain = _campaign(platform)
    _generate(platform, plain.id)
    assert rule(plain.id) is None

    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform, brand_id=brand.id)
    _generate(platform, campaign.id)
    kept = rule(campaign.id)
    assert kept is not None and kept.status == "passed"
    strict = BRAND.model_copy(
        update={"disclaimers": [Disclaimer(text="Hand wash only.", required_in=["email"])]}
    )
    platform.brands.change(ME, brand.id, strict, base=BRAND.fingerprint())
    email = _email(platform, campaign.id)
    data = email.version.artifact.data
    for part in data["emails"][1:]:
        part["body"] += " Hand wash only."
    data["emails"][0]["subject"] = "Not cheap"
    platform.campaigns.edit(ME, campaign.id, email.item.id, base=1, data=data)
    broken = rule(campaign.id)
    assert broken is not None
    assert [(f.title, f.path, f.quote, f.message) for f in broken.findings] == [
        ("Email sequence", "emails.0", "", 'This sentence is missing: "Hand wash only."'),
        ("Email sequence", "emails.0.subject", "cheap", 'EcoSip never uses "cheap".'),
    ]
    platform.brands.delete(ME, brand.id)
    gone = rule(campaign.id)
    assert gone is not None
    assert (gone.status, gone.unchecked) == (
        "not_checked",
        "The brand of this campaign was deleted.",
    )


def test_a_banned_term_is_added_once(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    added = platform.brands.ban_term(ME, brand.id, " best in class ").brand
    assert added.profile.banned_terms == [*BRAND.banned_terms, "best in class"]
    assert platform.brands.ban_term(ME, brand.id, "CHEAP ").brand == added
    assert added.profile.model_copy(update={"banned_terms": BRAND.banned_terms}) == BRAND
    for term, problem in (
        ("every day", "both preferred and banned: every day"),
        ("  ", "at least 1 character"),
        ("x" * 61, "at most 60 characters"),
    ):
        with pytest.raises(InvalidEditError, match=problem) as refused:
            platform.brands.ban_term(ME, brand.id, term)
        assert [p.path for p in refused.value.fields] == ["banned_terms"]
    with pytest.raises(MemoryNotFoundError):
        platform.brands.ban_term(OTHER, brand.id, "best")
    assert platform.brands.get(ME, brand.id).brand == added


def test_a_brand_that_changes_at_the_same_moment_is_not_overwritten(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    memory = platform.memory
    louder = BRAND.model_copy(update={"voice": "Loud."})
    read = memory.stored_brand

    def slow(scope: Scope, brand_id: str) -> Any:
        found = read(scope, brand_id)
        monkeypatch.setattr(memory, "stored_brand", read)
        platform.brands.change(ME, brand_id, louder, base=BRAND.fingerprint())
        return found

    monkeypatch.setattr(memory, "stored_brand", slow)
    with pytest.raises(ConflictError, match="changed after you opened it"):
        platform.brands.ban_term(ME, brand.id, "best")
    assert platform.brands.get(ME, brand.id).brand.profile == louder


def test_the_log_says_that_the_brand_was_changed(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform)
    platform.campaigns.update(ME, campaign.id, revision=1, brand_id=brand.id)
    ((newest, *_), _) = platform.reviews.activity(ME, campaign.id, limit=10)
    assert (newest.kind.value, newest.fields) == ("brief_changed", ("brand",))


def test_a_brand_that_is_taken_away_or_replaced_marks_the_texts(platform: Platform) -> None:
    first = platform.brands.create(ME, BRAND).brand
    second = platform.brands.create(ME, BRAND.model_copy(update={"name": "Nordlys"})).brand
    campaign = _campaign(platform)
    _generate(platform, campaign.id)
    for number, choice in enumerate((first.id, second.id), 1):
        platform.campaigns.update(ME, campaign.id, revision=number, brand_id=choice)
        assert _email(platform, campaign.id).outdated_by == ("brand",)
    platform.campaigns.update(ME, campaign.id, revision=3, name="Autumn")  # keeps the brand
    assert platform.campaigns.view(ME, campaign.id).brand == second
    platform.campaigns.update(ME, campaign.id, revision=4, brand_id=None)
    assert _email(platform, campaign.id).outdated_by == ()


def test_a_deleted_brand_is_said_and_needs_another_choice(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform, brand_id=brand.id)
    assert platform.brands.get(ME, brand.id).campaigns == 1
    assert [entry.campaigns for entry in platform.brands.all(ME)] == [1]
    platform.brands.delete(ME, brand.id)
    view = platform.campaigns.view(ME, campaign.id)
    assert (view.campaign.brand_id, view.brand) == (brand.id, None)
    with pytest.raises(ConflictError, match="was deleted"):
        platform.campaigns.plan(ME, campaign.id)
    with pytest.raises(ConflictError, match="was deleted"):
        platform.campaigns.generate(ME, campaign.id, revision=1)
    # Other changes are still saved, also by a page that sends the old choice along.
    platform.campaigns.update(ME, campaign.id, revision=1, name="Autumn", brand_id=brand.id)
    platform.campaigns.update(ME, campaign.id, revision=2, brand_id=None)
    assert platform.campaigns.plan(ME, campaign.id).expected_calls > 0


def test_only_a_known_brand_and_a_type_that_takes_one(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    theirs = platform.brands.create(OTHER, BRAND.model_copy(update={"name": "Nordlys"})).brand
    takes = {t.id: t.takes_brand for t in platform.campaigns.types()}
    assert takes["full-campaign"] and not takes["brand-kit"]
    for wrong in ("lost", theirs.id):
        with pytest.raises(ConfigurationError, match="Unknown brand"):
            _campaign(platform, brand_id=wrong)
    with pytest.raises(ConfigurationError, match="do not follow a brand"):
        _campaign(platform, "brand-kit", brand_id=brand.id)
    campaign = _campaign(platform, brand_id=brand.id)
    with pytest.raises(ConfigurationError, match="do not follow a brand"):
        platform.campaigns.update(
            ME, campaign.id, revision=1, workflow="brand-kit", brand_id=brand.id
        )
    # A type without a brand takes the choice away.
    changed = platform.campaigns.update(ME, campaign.id, revision=1, workflow="brand-kit")
    assert changed.brand_id is None


def test_a_copy_follows_the_same_brand(platform: Platform) -> None:
    brand = platform.brands.create(ME, BRAND).brand
    campaign = _campaign(platform, brand_id=brand.id)
    copy = platform.manager.duplicate(ME, campaign.id)
    assert copy.brand_id == brand.id
    assert platform.brands.get(ME, brand.id).campaigns == 2
