"""Saved audiences, and the campaigns that start from them (ADR-055)."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.audience import AudienceProfile, AudienceText, Persona, PersonaText
from campaign_forge.domain.campaign import AudienceUse, BriefDraft
from campaign_forge.exceptions import (
    CapacityError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
)
from campaign_forge.models import MAX_AUDIENCE_LEN
from campaign_forge.services import Platform
from campaign_forge.storage import AudienceStore, Database
from campaign_forge.storage import audiences as audiences_module

ME = Scope.local()
OTHER = Scope(org_id="local", user_id="someone-else")
COMMUTERS = AudienceText(
    name="Commuters",
    description="People who travel to work by train.",
    criteria=("25 to 45 years old", "lives in a city"),
    personas=(PersonaText(name="Mara", description="Two hours on the train every day."),),
)
TEXT = (
    "People who travel to work by train.\n"
    "Criteria: 25 to 45 years old; lives in a city.\n"
    "Mara: Two hours on the train every day."
)
BRIEF = BriefDraft(
    product_name="EcoSip Reusable Bottle",
    product_description="An insulated bottle that keeps drinks cold for 24 hours.",
    target_audience=TEXT,
    goal="drive summer sales",
    tone="fresh, practical",
    channels=["instagram", "email"],
)


# --------------------------------------------------------------------------- #
# The text
# --------------------------------------------------------------------------- #
def test_an_audience_as_the_brief_has_it() -> None:
    assert COMMUTERS.brief_text() == TEXT
    assert AudienceText(name="All", description=" Everyone. ").brief_text() == "Everyone."


def test_an_audience_fits_into_a_brief() -> None:
    longest = AudienceText(name="All", description="x" * MAX_AUDIENCE_LEN)
    assert BRIEF.model_copy(update={"target_audience": longest.brief_text()}).brief()
    with pytest.raises(ValidationError, match="17 characters longer than a brief can hold"):
        AudienceText(name="All", description=longest.description, criteria=("a job",))


def test_whoever_changes_a_suggested_persona_has_written_it() -> None:
    suggested = (
        Persona(name="Mara", description="Two hours on the train every day.", by="model"),
        Persona(name="Ole", description="Rides a bike.", by="model"),
    )
    text = COMMUTERS.model_copy(
        update={
            "personas": (
                PersonaText(name="Mara", description="Two hours on the train every day."),
                PersonaText(name="Ole", description="Rides a bike in the rain."),
                PersonaText(name="Ida", description="Works from home."),
            )
        }
    )
    signed = AudienceProfile.signed(text, suggested)
    assert [(p.name, p.by) for p in signed.personas] == [
        ("Mara", "model"),
        ("Ole", "person"),
        ("Ida", "person"),
    ]


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
@pytest.fixture
def store() -> Iterator[AudienceStore]:
    with contextlib.closing(Database()) as database:
        yield AudienceStore(database)


PROFILE = AudienceProfile.signed(COMMUTERS, ())


def _named(name: str) -> AudienceProfile:
    return PROFILE.model_copy(update={"name": name})


def test_a_change_needs_the_newest_revision(store: AudienceStore) -> None:
    first = store.create(ME, PROFILE)
    assert first.revision == 1
    second = store.change(ME, first.id, _named("Train riders"), revision=1)
    assert (second.revision, second.profile.name) == (2, "Train riders")
    with pytest.raises(ConflictError, match=r"revision 2, yours is 1"):
        store.change(ME, first.id, _named("Mine"), revision=1)
    assert store.get(ME, first.id) == second
    # Saving the same again is no change that a campaign would have to hear of.
    assert store.change(ME, first.id, second.profile, revision=2) == second


def test_one_of_two_changes_at_the_same_time_wins(tmp_path: Path) -> None:
    path = tmp_path / "audiences.db"
    with contextlib.closing(Database(path)) as one, contextlib.closing(Database(path)) as two:
        stores = [AudienceStore(one), AudienceStore(two)]
        first = stores[0].create(ME, PROFILE)
        together = threading.Barrier(2)
        refused: list[ConflictError] = []

        def change(store: AudienceStore, name: str) -> None:
            together.wait()
            try:
                store.change(ME, first.id, _named(name), revision=1)
            except ConflictError as exc:
                refused.append(exc)

        threads = [
            threading.Thread(target=change, args=(store, name))
            for store, name in zip(stores, ("A", "B"), strict=True)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(refused) == 1
        assert stores[0].get(ME, first.id).revision == 2


def test_an_audience_name_is_taken_once(store: AudienceStore) -> None:
    first = store.create(ME, PROFILE)
    other = store.create(ME, _named("Hikers"))
    with pytest.raises(ConflictError, match="already"):
        store.create(ME, _named("COMMUTERS"))
    with pytest.raises(ConflictError, match="already"):
        store.change(ME, other.id, _named("commuters"), revision=1)
    assert store.change(ME, first.id, _named("COMMUTERS"), revision=1).revision == 2
    assert [a.profile.name for a in store.all(ME)] == ["COMMUTERS", "Hikers"]
    assert store.create(OTHER, PROFILE).id != first.id


def test_the_number_of_audiences_has_a_limit(
    store: AudienceStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audiences_module, "MAX_AUDIENCES_PER_SCOPE", 1)
    store.create(ME, PROFILE)
    with pytest.raises(CapacityError, match="limit"):
        store.create(ME, _named("Hikers"))
    store.create(OTHER, PROFILE)


def test_a_key_in_an_audience_is_not_stored() -> None:
    key = "gsk_" + "a1B2" * 12
    with contextlib.closing(Database(secrets=(key, "k9ZqW3xY"))) as database:
        store = AudienceStore(database)
        saved = store.create(ME, PROFILE.model_copy(update={"description": f"People with {key}."}))
        assert key not in saved.profile.description
        # The mark is longer than this one, so the text would no longer fit.
        full = PROFILE.model_copy(
            update={"name": "Long", "description": "k9ZqW3xY" * (MAX_AUDIENCE_LEN // 8 - 20)}
        )
        with pytest.raises(ConfigurationError, match="too long"):
            store.create(ME, full)


def test_another_tenant_can_do_nothing_with_an_audience(store: AudienceStore) -> None:
    audience = store.create(ME, PROFILE)
    assert (store.all(OTHER), store.uses(OTHER)) == ([], {})
    with pytest.raises(NotFoundError):
        store.get(OTHER, audience.id)
    with pytest.raises(NotFoundError):
        store.change(OTHER, audience.id, _named("Taken"), revision=1)
    with pytest.raises(NotFoundError):
        store.delete(OTHER, audience.id)
    assert store.get(ME, audience.id) == audience


# --------------------------------------------------------------------------- #
# With campaigns
# --------------------------------------------------------------------------- #
@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            provider="fake",
            memory_db=tmp_path / "memory.db",
            runs_dir=tmp_path / "runs",
        ),
        background=False,
    )
    yield built
    built.close()


def _campaign(platform: Platform, use: AudienceUse | None, scope: Scope = ME) -> str:
    return platform.campaigns.create(
        scope, name="Summer", workflow="email-sequence", brief=BRIEF, audience=use
    ).id


def test_a_changed_audience_changes_no_campaign(platform: Platform) -> None:
    audience = platform.audiences.create(ME, COMMUTERS).audience
    campaign_id = _campaign(platform, AudienceUse(id=audience.id, revision=1))
    platform.campaigns.generate(ME, campaign_id, revision=1)
    before = platform.campaigns.view(ME, campaign_id)
    assert platform.audiences.get(ME, audience.id).campaigns == 1

    text = COMMUTERS.model_copy(update={"description": "People who take the bus."})
    changed = platform.audiences.change(ME, audience.id, text, revision=1)
    assert (changed.audience.revision, changed.campaigns) == (2, 1)
    after = platform.campaigns.view(ME, campaign_id)
    assert after.campaign == before.campaign  # its text, and the revision it is from
    assert [c.outdated for c in after.content] == [False, False]

    # Only when the campaign takes the new text over, its texts are from an older brief.
    platform.campaigns.update(
        ME,
        campaign_id,
        revision=1,
        brief=BRIEF.model_copy(update={"target_audience": text.brief_text()}),
        audience=AudienceUse(id=audience.id, revision=2),
    )
    assert all(c.outdated for c in platform.campaigns.view(ME, campaign_id).content)


def test_a_deleted_audience_leaves_the_text(platform: Platform) -> None:
    audience = platform.audiences.create(ME, COMMUTERS).audience
    use = AudienceUse(id=audience.id, revision=1)
    campaign_id = _campaign(platform, use)
    platform.audiences.delete(ME, audience.id)
    assert platform.audiences.all(ME) == []
    campaign = platform.campaigns.update(ME, campaign_id, revision=1, name="Autumn", audience=use)
    assert (campaign.audience, campaign.brief) == (use, BRIEF)
    with pytest.raises(ConfigurationError, match="Unknown audience"):
        _campaign(platform, use)


def test_a_campaign_names_only_an_audience_that_exists(platform: Platform) -> None:
    audience = platform.audiences.create(ME, COMMUTERS).audience
    for wrong, scope in (
        (AudienceUse(id="aud-lost", revision=1), ME),
        (AudienceUse(id=audience.id, revision=2), ME),
        (AudienceUse(id=audience.id, revision=1), OTHER),
    ):
        with pytest.raises(ConfigurationError, match="Unknown audience"):
            _campaign(platform, wrong, scope)
    plain = _campaign(platform, None)
    with pytest.raises(ConfigurationError, match="Unknown audience"):
        platform.campaigns.update(
            ME, plain, revision=1, audience=AudienceUse(id="aud-lost", revision=1)
        )


def test_a_copy_of_a_campaign_names_the_same_audience(platform: Platform) -> None:
    audience = platform.audiences.create(ME, COMMUTERS).audience
    use = AudienceUse(id=audience.id, revision=1)
    copy = platform.manager.duplicate(ME, _campaign(platform, use), name=None, texts=False)
    assert (copy.audience, copy.brief) == (use, BRIEF)
    assert platform.audiences.get(ME, audience.id).campaigns == 2


def test_an_audience_from_a_campaign_names_who_wrote_its_personas(platform: Platform) -> None:
    brief = BRIEF.model_copy(update={"target_audience": "commuters"})
    campaign = platform.campaigns.create(ME, name="Summer", workflow="full-campaign", brief=brief)
    draft = platform.audiences.draft(ME, campaign.id)
    assert (draft.name, draft.description, draft.personas) == ("Summer", "commuters", ())

    platform.campaigns.generate(ME, campaign.id, revision=1)
    draft = platform.audiences.draft(ME, campaign.id)
    assert draft.personas and {p.by for p in draft.personas} == {"demo"}
    assert platform.audiences.all(ME) == []  # a draft is not stored

    mine = PersonaText(name="Mara", description="Two hours on the train every day.")
    text = AudienceText(
        name="Commuters",
        description=draft.description,
        personas=(
            *(PersonaText(name=p.name, description=p.description) for p in draft.personas),
            mine,
        ),
    )
    entry = platform.audiences.create(ME, text, campaign_id=campaign.id)
    assert [p.by for p in entry.audience.profile.personas] == [
        *("demo" for _ in draft.personas),
        "person",
    ]
    # Without the campaign, nobody can say that a model wrote them.
    alone = platform.audiences.create(ME, text.model_copy(update={"name": "Mine"}))
    assert {p.by for p in alone.audience.profile.personas} == {"person"}
    # A later change keeps the author of what stays the same.
    shorter = text.model_copy(update={"personas": text.personas[:1]})
    again = platform.audiences.change(ME, entry.audience.id, shorter, revision=1)
    assert [p.by for p in again.audience.profile.personas] == ["demo"]


def test_an_audience_needs_a_brief_that_names_one(platform: Platform) -> None:
    empty = platform.campaigns.create(
        ME, name="Empty", workflow="email-sequence", brief=BriefDraft()
    )
    with pytest.raises(ConflictError, match="does not name an audience"):
        platform.audiences.draft(ME, empty.id)
    with pytest.raises(NotFoundError):
        platform.audiences.draft(OTHER, empty.id)


def test_personas_that_do_not_fit_are_left_out_of_a_draft(platform: Platform) -> None:
    brief = BRIEF.model_copy(update={"target_audience": "x" * (MAX_AUDIENCE_LEN - 10)})
    campaign = platform.campaigns.create(ME, name="Long", workflow="full-campaign", brief=brief)
    platform.campaigns.generate(ME, campaign.id, revision=1)
    assert platform.audiences.draft(ME, campaign.id).personas == ()
