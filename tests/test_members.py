"""The members of a workspace: links, passwords, roles, and what stays when somebody goes."""

from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.cli import main as cli_main
from campaign_forge.config import Settings, get_settings
from campaign_forge.domain import Role, Scope
from campaign_forge.domain.activity import ActivityEntry, ActivityKind
from campaign_forge.domain.audience import AudienceText
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.campaign import AudienceUse, BriefDraft, CampaignStatus
from campaign_forge.domain.campaign_sources import (
    CampaignSource,
    SourceDraft,
    bundle_of,
    digest_of,
)
from campaign_forge.domain.facts import FactDraft, FactKind
from campaign_forge.exceptions import (
    CapacityError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
    SignInError,
    TooManyAttemptsError,
    WeakPasswordError,
)
from campaign_forge.services import MemberService, Platform
from campaign_forge.services import members as members_module
from campaign_forge.services.backup import create_backup, restore_backup
from campaign_forge.storage import Database
from campaign_forge.storage import members as store_module
from campaign_forge.storage.activity import log
from campaign_forge.storage.migrations import MIGRATIONS
from tests.member_helpers import PASSWORD, join, quick

HERE = Scope.local()
KEY = "key-alpha-0123456789"
#: Written by the released version 2.2.1: for the user of the computer and for KEY each a
#: campaign with a run, an edited and approved text, a fact, a brand, an audience, a question to
#: the assistant, and an open session.
FILE_2_2_1 = Path(__file__).parent / "data" / "campaign_forge-2.2.1.db"
#: The same from 2.4.0, with what is new there: posts and emails that went to Buffer and Brevo
#: or wait for it, a text that waits for the webhook, and visits from Google Analytics.
FILE_2_4_0 = FILE_2_2_1.with_name("campaign_forge-2.4.0.db")
#: Destination, part and state of its deliveries, newest first.
DELIVERIES_2_4_0 = [
    ("webhook", None, "waiting"),
    ("buffer", 3, "waiting"),
    ("brevo", 1, "unknown"),
    ("buffer", 2, "failed"),
    ("buffer", 1, "delivered"),
]
NEW_PASSWORD = "another sentence with words"


def _settings(tmp_path: Path, **values: Any) -> Settings:
    options = {"provider": "fake", "memory_db": tmp_path / "memory.db", "runs_dir": tmp_path / "r"}
    return Settings(_env_file=None, **{**options, **values})  # type: ignore[arg-type]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = quick(Platform(_settings(tmp_path)))
    yield built
    built.close()


@pytest.fixture
def members(platform: Platform) -> MemberService:
    return platform.members


def _later(members: MemberService, monkeypatch: pytest.MonkeyPatch, by: timedelta) -> None:
    monkeypatch.setattr(members, "_clock", lambda: datetime.now(timezone.utc) + by)


# --------------------------------------------------------------------------- #
# Links
# --------------------------------------------------------------------------- #
def test_a_link_works_once(platform: Platform, members: MemberService) -> None:
    link = members.invite(HERE, name=" Ada  Rossi ", email=" Ada@Example.com", role=Role.OWNER)
    assert (link.member.name, link.member.email) == ("Ada Rossi", "ada@example.com")
    assert not link.member.joined and not members.exist()
    assert members.of_link(link.token) == link.member  # looking at it does not use it

    token, session = members.use_link(link.token, PASSWORD)
    assert session.member is not None and session.member.joined and members.exist()
    assert session.member.link_expires_at is None
    assert platform.sessions.find(token) == session
    assert session.scope == HERE and session.scope.person == "Ada Rossi"
    with pytest.raises(NotFoundError, match="was used"):
        members.use_link(link.token, NEW_PASSWORD)
    with pytest.raises(NotFoundError):
        members.of_link(link.token)
    members.sign_in("ada@example.com", PASSWORD)


def test_a_link_ends_after_three_days(
    members: MemberService, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = members.invite(HERE, name="Ada", email="ada@example.com", role=Role.OWNER)
    _later(members, monkeypatch, timedelta(days=3, minutes=-1))
    assert members.of_link(link.token)
    _later(members, monkeypatch, timedelta(days=3, minutes=1))
    with pytest.raises(NotFoundError, match="expired"):
        members.of_link(link.token)
    with pytest.raises(NotFoundError, match="expired"):
        members.use_link(link.token, PASSWORD)


def test_a_new_link_ends_the_one_before_but_not_the_password(
    platform: Platform, members: MemberService
) -> None:
    ada, token = join(platform, "Ada")
    first = members.new_link(HERE, ada.id)
    second = members.new_link(HERE, ada.id)
    with pytest.raises(NotFoundError):
        members.use_link(first.token, NEW_PASSWORD)
    # Until it is used, everything goes on: a link that was made by mistake locks nobody out.
    assert platform.sessions.find(token) and members.sign_in(ada.email, PASSWORD)

    members.use_link(second.token, NEW_PASSWORD)
    assert platform.sessions.find(token) is None  # every older session has ended
    with pytest.raises(SignInError):
        members.sign_in(ada.email, PASSWORD)
    assert members.sign_in(ada.email, NEW_PASSWORD)


def test_a_weak_password_does_not_use_up_the_link(members: MemberService) -> None:
    link = members.invite(HERE, name="Ada", email="ada@example.com", role=Role.OWNER)
    with pytest.raises(WeakPasswordError, match="15 characters"):
        members.use_link(link.token, "short")
    assert members.use_link(link.token, PASSWORD)


def test_neither_a_token_nor_a_password_is_in_the_file(platform: Platform, tmp_path: Path) -> None:
    ada, token = join(platform, "Ada")
    link = platform.members.new_link(HERE, ada.id)
    platform.close()
    content = b"".join(path.read_bytes() for path in tmp_path.glob("memory.db*"))
    assert b"ada@example.com" in content
    for secret in (token, link.token, PASSWORD):
        assert secret.encode() not in content


# --------------------------------------------------------------------------- #
# Inviting
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("name", "email"),
    [
        ("", "ada@example.com"),
        ("A" * 81, "ada@example.com"),
        ("Ada\u202e", "ada@example.com"),  # would turn the text behind it around
        ("Ada", "ada"),
        ("Ada", "ada@example.com, eve@example.com"),
        ("Ada", f"{'a' * 250}@example.com"),
    ],
)
def test_a_name_or_an_address_that_cannot_be_used(
    members: MemberService, name: str, email: str
) -> None:
    with pytest.raises(ConfigurationError):
        members.invite(HERE, name=name, email=email, role=Role.OWNER)
    assert members.all(HERE) == []


def test_every_name_and_address_is_there_once(platform: Platform, members: MemberService) -> None:
    join(platform, "Ada")
    with pytest.raises(ConflictError, match="name 'ADA'"):
        members.invite(HERE, name="ADA", email="other@example.com", role=Role.VIEWER)
    with pytest.raises(ConflictError, match="belongs to a member"):
        members.invite(HERE, name="Bea", email="ADA@example.com", role=Role.VIEWER)
    elsewhere = Scope(org_id="api", user_id="key-1")
    with pytest.raises(ConflictError, match="belongs to a member"):
        members.invite(elsewhere, name="Ada", email="ada@example.com", role=Role.OWNER)
    members.invite(elsewhere, name="Ada", email="ada@other.example", role=Role.OWNER)


def test_a_workspace_starts_with_an_owner_and_has_a_limit(
    members: MemberService, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ConflictError, match="first member"):
        members.invite(HERE, name="Ada", email="ada@example.com", role=Role.EDITOR)
    monkeypatch.setattr(store_module, "MAX_MEMBERS", 1)
    members.invite(HERE, name="Ada", email="ada@example.com", role=Role.OWNER)
    with pytest.raises(CapacityError):
        members.invite(HERE, name="Bea", email="bea@example.com", role=Role.EDITOR)


# --------------------------------------------------------------------------- #
# Roles and leaving
# --------------------------------------------------------------------------- #
def test_the_last_owner_who_can_sign_in_stays(platform: Platform, members: MemberService) -> None:
    ada, _ = join(platform, "Ada")
    invited = members.invite(HERE, name="Bea", email="bea@example.com", role=Role.OWNER)
    for change in (
        lambda: members.set_role(HERE, ada.id, Role.VIEWER),
        lambda: members.remove(HERE, ada.id),
    ):
        with pytest.raises(ConflictError, match="only owner who can sign in"):
            change()  # Bea may never come
    members.use_link(invited.token, PASSWORD)
    assert members.set_role(HERE, ada.id, Role.VIEWER).role is Role.VIEWER
    with pytest.raises(ConflictError):
        members.remove(HERE, invited.member.id)
    members.remove(HERE, ada.id)
    assert [member.name for member in members.all(HERE)] == ["Bea"]


def test_a_mistyped_first_owner_can_be_taken_back(members: MemberService) -> None:
    link = members.invite(HERE, name="Ada", email="adaa@example.com", role=Role.OWNER)
    members.remove(HERE, link.member.id)
    assert members.all(HERE) == []
    with pytest.raises(NotFoundError):
        members.use_link(link.token, PASSWORD)
    members.invite(HERE, name="Ada", email="ada@example.com", role=Role.OWNER)


def test_who_is_removed_is_signed_out_and_forgotten(
    platform: Platform, members: MemberService, tmp_path: Path
) -> None:
    join(platform, "Ada")
    bea, token = join(platform, "Bea", Role.EDITOR)
    members.remove(HERE, bea.id)
    assert platform.sessions.find(token) is None
    with pytest.raises(SignInError):
        members.sign_in(bea.email, PASSWORD)
    platform.close()
    content = b"".join(path.read_bytes() for path in tmp_path.glob("memory.db*"))
    assert b"bea@example.com" not in content and b"ada@example.com" in content


def test_another_workspace_can_do_nothing_with_a_member(
    platform: Platform, members: MemberService
) -> None:
    ada, token = join(platform, "Ada")
    join(platform, "Bea")
    elsewhere = Scope(org_id="api", user_id="key-1")
    join(platform, "Eve", scope=elsewhere)
    for attempt in (
        lambda: members.set_role(elsewhere, ada.id, Role.VIEWER),
        lambda: members.remove(elsewhere, ada.id),
        lambda: members.new_link(elsewhere, ada.id),
    ):
        with pytest.raises(NotFoundError):
            attempt()
    session = platform.sessions.find(token)
    assert session is not None and session.member == ada
    assert [member.name for member in members.all(elsewhere)] == ["Eve"]


# --------------------------------------------------------------------------- #
# Signing in
# --------------------------------------------------------------------------- #
def test_a_wrong_password_and_an_unknown_address_look_the_same(
    platform: Platform, members: MemberService
) -> None:
    join(platform, "Ada")
    invited = members.invite(HERE, name="Bea", email="bea@example.com", role=Role.EDITOR)
    said = set()
    for email in ("ada@example.com", "nobody@example.com", invited.member.email):
        with pytest.raises(SignInError) as error:
            members.sign_in(email, "not the right password")
        said.add(str(error.value))
    assert len(said) == 1


@pytest.mark.parametrize("email", ["ada@example.com", "nobody@example.com"])
def test_attempts_are_limited_for_each_address_and_the_wait_ends(
    platform: Platform,
    members: MemberService,
    monkeypatch: pytest.MonkeyPatch,
    email: str,
) -> None:
    """Whoever knows an address can make its owner wait, but not lock the owner out."""
    ada, token = join(platform, "Ada")
    now = 1000.0
    monkeypatch.setattr(members.attempts, "_clock", lambda: now)
    for _ in range(members_module.ATTEMPTS):
        with pytest.raises(SignInError):
            members.sign_in(email, "not the right password")
    for password in ("not the right password", PASSWORD):  # no difference to see
        with pytest.raises(TooManyAttemptsError) as error:
            members.sign_in(email.upper(), password)
        assert 0 < error.value.retry_after <= 15 * 60
    join(platform, "Bea", Role.VIEWER)
    assert members.sign_in("bea@example.com", PASSWORD)  # nobody else waits

    assert platform.sessions.find(token)  # who is signed in goes on
    now += 15 * 60 + 1
    assert members.sign_in(ada.email, PASSWORD)


def test_a_new_link_opens_an_account_that_somebody_keeps_busy(
    platform: Platform, members: MemberService
) -> None:
    ada, _ = join(platform, "Ada")
    for _ in range(members_module.ATTEMPTS):
        with pytest.raises(SignInError):
            members.sign_in(ada.email, "not the right password")
    assert members.use_link(members.new_link(HERE, ada.id).token, NEW_PASSWORD)


def test_a_password_change_ends_every_other_session(
    platform: Platform, members: MemberService
) -> None:
    ada, first = join(platform, "Ada")
    second, _ = members.sign_in(ada.email, PASSWORD)
    link = members.new_link(HERE, ada.id)
    with pytest.raises(SignInError, match="current password"):
        members.change_password(ada, current="not the right password", new=NEW_PASSWORD)
    with pytest.raises(WeakPasswordError):
        members.change_password(ada, current=PASSWORD, new="short")
    assert platform.sessions.find(first) and platform.sessions.find(second)

    third, _ = members.change_password(ada, current=PASSWORD, new=NEW_PASSWORD)
    assert platform.sessions.find(first) is None and platform.sessions.find(second) is None
    assert platform.sessions.find(third)
    with pytest.raises(NotFoundError):  # a link from before would undo it
        members.use_link(link.token, PASSWORD)


def test_a_password_that_changes_while_it_is_compared_opens_nothing(
    platform: Platform, members: MemberService, monkeypatch: pytest.MonkeyPatch
) -> None:
    ada, _ = join(platform, "Ada")
    real = members.passwords.verify

    def slow(password: str, stored: str | None) -> bool:
        right = real(password, stored)
        monkeypatch.setattr(members.passwords, "verify", real)
        members.use_link(members.new_link(HERE, ada.id).token, NEW_PASSWORD)
        return right

    monkeypatch.setattr(members.passwords, "verify", slow)
    with pytest.raises(SignInError):
        members.sign_in(ada.email, PASSWORD)
    assert len(platform.sessions.open_sessions(HERE, member=ada)) == 1  # of the new password


def test_sessions_of_people_and_of_the_computer_are_apart(platform: Platform) -> None:
    local, _ = platform.sessions.open(HERE)
    ada, of_ada = join(platform, "Ada")
    bea, of_bea = join(platform, "Bea", Role.VIEWER)
    for member, token in ((None, local), (ada, of_ada), (bea, of_bea)):
        (session,) = platform.sessions.open_sessions(HERE, token, member=member)
        assert session.current
    assert platform.sessions.close_all(HERE, member=bea) == 1
    assert platform.sessions.find(local) and platform.sessions.find(of_ada)
    assert platform.sessions.close_all(HERE) == 1
    assert platform.sessions.find(local) is None and platform.sessions.find(of_ada)


# --------------------------------------------------------------------------- #
# Who did it
# --------------------------------------------------------------------------- #
def test_the_log_the_approval_and_the_version_have_the_name(platform: Platform) -> None:
    ada, _ = join(platform, "Ada")
    bea, _ = join(platform, "Bea", Role.EDITOR)
    brief = BriefDraft(
        product_name="EcoSip",
        product_description="A steel bottle.",
        target_audience="Commuters",
        goal="Sell",
        tone="plain",
        channels=["Facebook"],
    )
    campaign = platform.campaigns.create(bea.scope, name="Summer", workflow="ad-pack", brief=brief)
    platform.campaigns.generate(bea.scope, campaign.id, revision=1)
    assert platform.runs.wait(30)
    text = platform.campaigns.view(ada.scope, campaign.id).content[0]  # she reads it first
    assert text.version.saved_by is None  # and did not write it

    data = json.loads(json.dumps(text.version.artifact.data))
    next(iter(data["variants"]))["headline"] = "Cold all day"
    edited = platform.campaigns.edit(bea.scope, campaign.id, text.item.id, data=data, base=1)
    assert edited.version.saved_by == "Bea"
    with pytest.raises(ConflictError, match="Version 2 was saved by Bea after you opened"):
        platform.campaigns.edit(ada.scope, campaign.id, text.item.id, data=data, base=1)
    with pytest.raises(ConflictError, match="Version 2 was saved by Bea after you opened"):
        platform.launch.approve(ada.scope, campaign.id, text.item.id, version=1)
    approved = platform.launch.approve(ada.scope, campaign.id, text.item.id, version=2)
    assert approved.approval is not None and approved.approval.approved_by == "Ada"
    platform.assistant.ask(bea.scope, campaign.id, "What is missing?")
    assert platform.assistant.runs.wait(30)
    (turn,) = platform.assistant.conversation(ada.scope, campaign.id).turns
    assert turn.turn.asked_by == "Bea"

    platform.members.remove(HERE, bea.id)
    entries, _ = platform.reviews.activity(HERE, campaign.id, limit=50)
    who = {entry.kind: entry.person for entry in entries}
    assert who[ActivityKind.CREATED] == who[ActivityKind.TEXT_EDITED] == "Bea"
    assert who[ActivityKind.TEXT_APPROVED] == "Ada"
    assert who[ActivityKind.RUN_STARTED] == "Bea"
    assert who[ActivityKind.RUN_STOPPED] is None  # that was the program


def test_the_changes_of_two_people_to_a_brief_are_two_entries(platform: Platform) -> None:
    """The brief saves itself, so the changes of one person within ten minutes are one entry."""
    ada, _ = join(platform, "Ada")
    bea, _ = join(platform, "Bea", Role.EDITOR)
    campaign = platform.campaigns.create(
        ada.scope, name="Summer", workflow="ad-pack", brief=BriefDraft()
    )
    for revision, (member, goal) in enumerate(
        ((ada, "Sell"), (ada, "Sell more"), (bea, "Sell less"), (ada, "Sell")), 1
    ):
        platform.campaigns.update(
            member.scope, campaign.id, revision=revision, brief=BriefDraft(goal=goal)
        )
    entries, _ = platform.reviews.activity(HERE, campaign.id, limit=50)
    changes = [e.person for e in entries if e.kind is ActivityKind.BRIEF_CHANGED]
    assert changes == ["Ada", "Bea", "Ada"]


def test_the_person_is_in_no_run_and_in_no_comparison() -> None:
    scope = Scope(org_id="local", user_id="local", person="Ada")
    assert scope == HERE and hash(scope) == hash(HERE)
    assert "person" not in scope.model_dump() and "Ada" not in scope.model_dump_json()
    assert scope != Scope(org_id="local", user_id="other", person="Ada")


# --------------------------------------------------------------------------- #
# Who was first
# --------------------------------------------------------------------------- #
def _team(platform: Platform) -> tuple[Scope, Scope, Scope]:
    """Ada and Bea in the workspace of this computer, and Eve in another one."""
    ada, _ = join(platform, "Ada")
    bea, _ = join(platform, "Bea", Role.EDITOR)
    eve, _ = join(platform, "Eve", scope=Scope(org_id="api", user_id="key-1"))
    return ada.scope, bea.scope, eve.scope


def _summer(platform: Platform, scope: Scope) -> str:
    brief = BriefDraft()
    return platform.campaigns.create(scope, name="Summer", workflow="ad-pack", brief=brief).id


def _refused(change: Callable[[], object]) -> str:
    """What somebody hears whose change comes second."""
    with pytest.raises(ConflictError) as error:
        change()
    return str(error.value)


def _unknown(change: Callable[[], object]) -> None:
    """Another workspace has no such thing, and hears no name."""
    with pytest.raises(NotFoundError) as error:
        change()
    assert "Bea" not in str(error.value)


def _price(value: str) -> FactDraft:
    return FactDraft(label="Price", kind=FactKind.PRICE, value=value)


def _survey(text: str) -> SourceDraft:
    return SourceDraft(title="Survey", text=text)


def _commuters(by: str) -> AudienceText:
    return AudienceText(name="Commuters", description=f"By {by}")


def _voice(words: str) -> BrandProfile:
    return BrandProfile(name="EcoSip", voice=words)


def test_who_changes_a_campaign_second_hears_who_was_first(
    platform: Platform, tmp_path: Path
) -> None:
    """The brief, the audience, the status and the sources give a campaign a new revision. What
    the program does by itself gives none, so it is never the one that was first."""
    ada, bea, eve = _team(platform)
    campaigns = platform.campaigns
    brief = BriefDraft(
        product_name="EcoSip",
        product_description="A steel bottle.",
        target_audience="Commuters",
        goal="Sell",
        tone="plain",
        channels=["Facebook"],
    )
    campaign = campaigns.create(ada, name="Summer", workflow="ad-pack", brief=brief).id

    def late(revision: int, scope: Scope = ada) -> str:
        mine = brief.model_copy(update={"goal": "Sell more"})
        return _refused(lambda: campaigns.update(scope, campaign, revision=revision, brief=mine))

    campaigns.update(bea, campaign, revision=1, brief=brief.model_copy(update={"tone": "warm"}))
    campaigns.generate(bea, campaign, revision=2)  # the program notes that it is planned now
    assert platform.runs.wait(30)
    assert "was changed by Bea after you opened it (revision 2, yours is 1)." in late(1)
    _unknown(lambda: campaigns.update(eve, campaign, revision=1, brief=brief))

    campaigns.update(ada, campaign, revision=2, brief=brief)
    platform.sources.add(bea, campaign, _survey("Cold water."))
    assert "was changed by Bea after you opened it (revision 4, yours is 3)." in late(3)
    (line,) = platform.sources.view(HERE, campaign).lines
    platform.sources.remove(HERE, campaign, line.source.id, revision=1)
    assert "was changed after you opened it (revision 5, yours is 4)." in late(4)

    campaigns.update(ada, campaign, revision=5, brief=brief.model_copy(update={"tone": "dry"}))
    saved = platform.audiences.create(bea, _commuters("train")).audience
    # The same text for the audience that is saved now: the history has no entry for it.
    use = AudienceUse(id=saved.id, revision=saved.revision)
    campaigns.update(bea, campaign, revision=6, audience=use)
    assert "was changed by Bea after you opened it (revision 7, yours is 6)." in late(6)

    check = platform.launch.view(ada, campaign).check
    assert check is not None
    platform.launch.change(
        ada, campaign, CampaignStatus.ACTIVE, revision=7, seen=check.digest(), reason="It is time."
    )
    assert "was changed by Ada after you opened it (revision 8, yours is 7)." in late(7, bea)
    # A copy is the work of who made it.
    copy = platform.manager.duplicate(bea, campaign).id
    with contextlib.closing(sqlite3.connect(tmp_path / "memory.db")) as conn:
        rows = conn.execute("SELECT id, revision, changed_by FROM campaigns ORDER BY rowid")
        assert rows.fetchall() == [(campaign, 8, "Ada"), (copy, 1, "Bea")]


def test_who_changes_a_fact_second_hears_who_was_first(platform: Platform) -> None:
    ada, bea, eve = _team(platform)
    facts, campaign = platform.facts, _summer(platform, ada)
    fact = facts.add(ada, campaign, _price("29 EUR")).id
    facts.update(bea, campaign, fact, _price("31 EUR"), revision=1)

    def late(scope: Scope) -> list[Callable[[], object]]:
        """Three ways to go on from the fact as it was at first."""
        return [
            lambda: facts.update(scope, campaign, fact, _price("27 EUR"), revision=1),
            lambda: facts.remove(scope, campaign, fact, revision=1),
            lambda: facts.replace_in_brief(scope, campaign, fact, revision=1, campaign_revision=1),
        ]

    for change in late(ada):
        said = _refused(change)
        assert "'Price' was changed by Bea after you opened it. It is now '31 EUR'." in said
    for change in late(eve):
        _unknown(change)
    # The copy of a campaign has facts of its own, and they are the work of who made it.
    (copied,) = facts.view(ada, platform.manager.duplicate(ada, campaign).id).lines
    assert (copied.fact.revision, copied.fact.changed_by) == (1, "Ada")
    # Who has the computer has no name, and Bea is not the last one any more.
    facts.update(HERE, campaign, fact, _price("33 EUR"), revision=2)
    for change in late(ada):
        said = _refused(change)
        assert "'Price' was changed after you opened it. It is now '33 EUR'." in said


def test_who_changes_a_source_second_hears_who_was_first(platform: Platform) -> None:
    ada, bea, eve = _team(platform)
    sources, campaign = platform.sources, _summer(platform, ada)
    sources.add(ada, campaign, _survey("Cold water."))
    (line,) = sources.view(ada, campaign).lines
    source = line.source.id
    sources.update(bea, campaign, source, _survey("Cold water all day."), revision=1)

    def late(scope: Scope) -> list[Callable[[], object]]:
        return [
            lambda: sources.update(scope, campaign, source, _survey("Warm water."), revision=1),
            lambda: sources.remove(scope, campaign, source, revision=1),
        ]

    for change in late(ada):
        assert "'Survey' was changed by Bea after you opened it." in _refused(change)
    for change in late(eve):
        _unknown(change)
    # A run reads the same, whoever changed it.
    (named,) = (line.source for line in sources.view(ada, campaign).lines)
    nameless = named.model_copy(update={"changed_by": None})
    assert named.changed_by == "Bea"
    assert digest_of([named]) == digest_of([nameless])
    assert bundle_of([named]) == bundle_of([nameless])
    # The copy of a campaign has sources of its own, and they are the work of who made it.
    (copied,) = sources.view(ada, platform.manager.duplicate(ada, campaign).id).lines
    assert (copied.source.revision, copied.source.changed_by) == (1, "Ada")

    sources.update(HERE, campaign, source, _survey("Water."), revision=2)
    for change in late(ada):
        assert "'Survey' was changed after you opened it." in _refused(change)


def test_who_changes_an_audience_second_hears_who_was_first(platform: Platform) -> None:
    ada, bea, eve = _team(platform)
    audiences = platform.audiences
    audience = audiences.create(ada, _commuters("train")).audience.id
    audiences.change(bea, audience, _commuters("bus"), revision=1)

    def late(scope: Scope) -> object:
        return audiences.change(scope, audience, _commuters("bike"), revision=1)

    said = _refused(lambda: late(ada))
    assert "was changed by Bea after you opened it (revision 2, yours is 1)." in said
    _unknown(lambda: late(eve))
    audiences.change(HERE, audience, _commuters("ferry"), revision=2)
    said = _refused(lambda: late(ada))
    assert "was changed after you opened it (revision 3, yours is 1)." in said


def test_who_changes_a_brand_second_hears_who_was_first(platform: Platform) -> None:
    ada, bea, eve = _team(platform)
    brands = platform.brands
    brand = brands.create(ada, _voice("plain")).brand
    opened = brand.profile.fingerprint()
    newer = brands.change(bea, brand.id, _voice("plain and warm"), base=opened).brand

    def late(scope: Scope) -> object:
        return brands.change(scope, brand.id, _voice("dry"), base=opened)

    not_saved = "after you opened it. Your change was not saved."
    assert _refused(lambda: late(ada)) == f"The brand was changed by Bea {not_saved}"
    _unknown(lambda: late(eve))
    brands.change(HERE, brand.id, _voice("warm"), base=newer.profile.fingerprint())
    assert _refused(lambda: late(ada)) == f"The brand was changed {not_saved}"
    # One banned word more is a change too, and so is a new brand in the place of a deleted one.
    brands.ban_term(bea, brand.id, "cheap")
    assert _refused(lambda: late(ada)) == f"The brand was changed by Bea {not_saved}"
    brands.delete(HERE, brand.id)
    assert brands.create(ada, _voice("another one")).brand.id == brand.id
    assert _refused(lambda: late(bea)) == f"The brand was changed by Ada {not_saved}"


# --------------------------------------------------------------------------- #
# A database from before
# --------------------------------------------------------------------------- #
def _people_see(platform: Platform, scope: Scope, name: str, *, services: bool) -> None:
    """Everything that a released version has written for this scope. ``services``: also what
    went to Buffer, Brevo and the webhook, and what came from Google Analytics."""
    ((row,), _) = platform.campaigns.page(scope, limit=5)
    assert row.campaign.name == name
    view = platform.campaigns.view(scope, row.campaign.id)
    text = platform.campaigns.content(scope, row.campaign.id, view.content[0].item.id)
    assert text.newest == 2 and text.version.saved_by is None
    assert text.approval is not None and text.approval.approved_by is None
    assert len(platform.facts.view(scope, row.campaign.id).lines) == 1
    assert len(platform.assistant.conversation(scope, row.campaign.id).turns) == 1
    assert [entry.brand.profile.name for entry in platform.brands.all(scope)] == ["EcoSip"]
    assert [a.audience.profile.name for a in platform.audiences.all(scope)] == ["Commuters"]
    entries, _ = platform.reviews.activity(scope, row.campaign.id, limit=50)
    assert len(entries) == (13 if services else 7)
    assert all(entry.person is None for entry in entries)
    sent, _ = platform.deliveries(scope, limit=10)
    found = [(one.destination.value, one.part, one.status.value) for one in sent]
    assert found == (DELIVERIES_2_4_0 if services else [])
    assert all(one.sent_by is None for one in sent)
    results = platform.results.view(scope, row.campaign.id)
    assert [entry.source for entry in results.imports] == (["ga4"] if services else [])
    assert (results.total.visits if results.total else None) == (40 if services else None)
    (run,) = platform.executions(scope).runs
    assert platform.execution(scope, run.run_id).record is not None


@pytest.mark.parametrize(
    ("file", "number"), [(FILE_2_2_1, 8), (FILE_2_4_0, 10)], ids=["2.2.1", "2.4.0"]
)
def test_a_file_of_an_older_version_shows_everything_before_and_after_the_first_owner(
    tmp_path: Path, file: Path, number: int
) -> None:
    pytest.importorskip("fastapi")
    from campaign_forge.api.gate import scope_for

    path = Path(shutil.copy(file, tmp_path / "memory.db"))
    services = file is FILE_2_4_0
    settings = _settings(tmp_path, run_store="sqlite", api_keys=KEY)
    platform = quick(Platform(settings))
    try:
        for scope, name in ((HERE, "Of the computer"), (scope_for(KEY), "Of the key")):
            _people_see(platform, scope, name, services=services)
            # A browser that was signed in stays so.
            session = platform.sessions.find(f"session-of-{scope.org_id}")
            assert session is not None and session.scope == scope and session.member is None

        for person, scope, name in (
            ("Ada", HERE, "Of the computer"),
            ("Bea", scope_for(KEY), "Of the key"),
        ):
            owner, _ = join(platform, person, scope=scope)
            _people_see(platform, owner.scope, name, services=services)
            _people_see(platform, scope, name, services=services)
    finally:
        platform.close()
    assert list(tmp_path.glob(f"*.v{number}-*.bak")) and path.exists()


def _interview_of_2_5_0(database: Database) -> str:
    """Give the campaign of the user of the computer a source, as the released version 2.5.0
    stored one, and return the id of the campaign.

    In plain SQL: the store of today knows a column that this database does not have.
    """
    moment = "2026-12-30T10:00:00.000000+00:00"
    with database.write() as conn:
        (campaign,) = conn.execute(
            "SELECT id FROM campaigns WHERE user_id = ?", (HERE.user_id,)
        ).fetchone()
        source = CampaignSource(
            id="src-0123456789ab",
            campaign_id=campaign,
            title="Interview",
            text="The old one leaks.",
            created_at=moment,
            updated_at=moment,
        )
        conn.execute(
            "INSERT INTO campaign_sources (id, org_id, user_id, campaign_id, title, content, url, "
            "dated, revision, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, '', NULL, 1, ?, ?)",
            (source.id, "local", "local", campaign, source.title, source.text, moment, moment),
        )
        conn.execute(
            "UPDATE campaigns SET sources_digest = ?, revision = revision + 1 WHERE id = ?",
            (digest_of([source]), campaign),
        )
        entry = ActivityEntry(kind=ActivityKind.SOURCE_ADDED, note=source.title)
        log(conn, database, HERE, campaign, entry)
    return str(campaign)


def test_a_file_that_has_the_sources_of_a_campaign_gets_the_members(tmp_path: Path) -> None:
    """They came one migration before the members."""
    path = Path(shutil.copy(FILE_2_4_0, tmp_path / "memory.db"))
    earlier = tuple(migration for migration in MIGRATIONS if migration.number < 12)
    with contextlib.closing(Database(path, migrations=earlier)) as database:
        campaign = _interview_of_2_5_0(database)
    platform = quick(Platform(_settings(tmp_path)))
    try:
        before = platform.sources.view(HERE, campaign)
        assert [line.source.title for line in before.lines] == ["Interview"]
        ada, _ = join(platform, "Ada")
        assert platform.sources.view(ada.scope, campaign) == before
        survey = SourceDraft(title="Survey", text="Cold water.")
        platform.sources.add(ada.scope, campaign, survey)
        entries, _ = platform.reviews.activity(HERE, campaign, limit=2)
        assert [(entry.note, entry.person) for entry in entries] == [
            ("Survey", "Ada"),
            ("Interview", None),
        ]
    finally:
        platform.close()
    assert list(tmp_path.glob("*.v11-*.bak"))


def test_what_was_stored_before_names_nobody_until_a_member_changes_it(tmp_path: Path) -> None:
    """A campaign, a fact, an audience and a brand of 2.4.0 and a source of 2.5.0, in a file as
    3.0.0 leaves it: it has the members, and migration 12 is its last one."""
    path = Path(shutil.copy(FILE_2_4_0, tmp_path / "memory.db"))
    earlier = tuple(migration for migration in MIGRATIONS if migration.number < 13)
    with contextlib.closing(Database(path, migrations=earlier)) as database:
        campaign = _interview_of_2_5_0(database)
    platform = quick(Platform(_settings(tmp_path)))
    try:
        ada, bea = (join(platform, *who)[0].scope for who in (("Ada",), ("Bea", Role.EDITOR)))
        (fact,) = (line.fact.id for line in platform.facts.view(HERE, campaign).lines)
        (source,) = (line.source.id for line in platform.sources.view(HERE, campaign).lines)
        (audience,) = (entry.audience.id for entry in platform.audiences.all(HERE))
        (brand,) = (entry.brand for entry in platform.brands.all(HERE))
        opened = brand.profile.fingerprint()

        def late(revision: int, base: str) -> list[Callable[[], object]]:
            """What Ada sends, who has read something else than is there."""
            draft, survey, people = _price("27 EUR"), _survey("Warm water."), _commuters("bike")
            return [
                lambda: platform.campaigns.update(ada, campaign, revision=99, brief=BriefDraft()),
                lambda: platform.facts.update(ada, campaign, fact, draft, revision=revision),
                lambda: platform.sources.update(ada, campaign, source, survey, revision=revision),
                lambda: platform.audiences.change(ada, audience, people, revision=revision),
                lambda: platform.brands.change(ada, brand.id, _voice("dry"), base=base),
            ]

        for change in late(2, "another one"):
            assert " was changed after you opened it" in _refused(change)
        platform.facts.update(bea, campaign, fact, _price("31 EUR"), revision=1)
        platform.sources.update(bea, campaign, source, _survey("Cold water."), revision=1)
        platform.audiences.change(bea, audience, _commuters("bus"), revision=1)
        platform.brands.change(bea, brand.id, _voice("plain and warm"), base=opened)
        for change in late(1, opened):
            assert " was changed by Bea after you opened it" in _refused(change)
    finally:
        platform.close()
    assert list(tmp_path.glob("*.v12-*.bak")) and path.exists()


# --------------------------------------------------------------------------- #
# Backup
# --------------------------------------------------------------------------- #
def test_a_backup_has_the_members_but_nothing_that_signs_in(
    platform: Platform, tmp_path: Path
) -> None:
    ada, _ = join(platform, "Ada")
    platform.members.invite(HERE, name="Bea", email="bea@example.com", role=Role.VIEWER)
    target = tmp_path / "backup.zip"
    create_backup(platform.settings, target, version="1")
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    settings = _settings(elsewhere)
    restore_backup(settings, target)
    with contextlib.closing(sqlite3.connect(settings.memory_db)) as conn:
        assert conn.execute("SELECT count(*) FROM browser_sessions").fetchone() == (0,)
        assert conn.execute(
            "SELECT name, role, password_hash, link_hash FROM members ORDER BY name"
        ).fetchall() == [("Ada", "owner", None, None), ("Bea", "viewer", None, None)]
    again = quick(Platform(settings))
    try:
        assert not again.members.exist()
        assert again.members.use_link(again.members.new_link(HERE, ada.id).token, PASSWORD)
    finally:
        again.close()


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #
@pytest.fixture
def command_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)  # no .env
    path = Path(shutil.copy(FILE_2_2_1, tmp_path / "memory.db"))
    monkeypatch.setenv("CF_MEMORY_DB", str(path))
    monkeypatch.setenv("CF_PROVIDER", "fake")
    monkeypatch.delenv("CF_API_KEYS", raising=False)
    return path


def test_the_command_line_makes_the_first_owner(
    command_line: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli_main(["members", "list"]) == 0
    assert "no members" in capsys.readouterr().out
    assert cli_main(["members", "add-owner", "Ada", "ada@example.com"]) == 0
    printed = capsys.readouterr().out
    assert "owner of the 1 campaigns of this computer" in printed
    assert "http://127.0.0.1:8000/join#token=" in printed

    assert cli_main(["members", "link", "ADA@example.com", "--json"]) == 0
    link = json.loads(capsys.readouterr().out)["link"]
    settings = _settings(command_line.parent)
    platform = quick(Platform(settings))
    try:
        platform.members.use_link(link.split("#token=")[1], PASSWORD)
    finally:
        platform.close()
    assert cli_main(["members", "list", "--json"]) == 0
    (row,) = json.loads(capsys.readouterr().out)
    assert (row["name"], row["role"], row["joined"], row["key"]) == ("Ada", "owner", True, 0)
    assert "password" not in str(row) and "token" not in str(row)
    assert cli_main(["members", "link", "nobody@example.com"]) == 1
    assert cli_main(["members", "add-owner", "Ada", "ada2@example.com"]) == 1


def test_it_asks_whose_campaigns_if_that_is_not_clear(
    command_line: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("fastapi")
    monkeypatch.setenv("CF_API_KEYS", f"key-unused-0123456789,{KEY}")
    ada = ["members", "add-owner", "Ada", "ada@example.com", "--address", "https://forge.test/"]
    assert cli_main(ada) == 2
    said = " ".join(capsys.readouterr().out.split())
    assert "--key 0: this computer, 1 campaigns" in said
    assert "--key 2: key 2 of CF_API_KEYS, 1 campaigns" in said and "--key 1" not in said
    assert KEY not in said
    assert cli_main([*ada, "--key", "3"]) == 2
    assert cli_main([*ada, "--key", "2"]) == 0
    assert "https://forge.test/join#token=" in capsys.readouterr().out

    # Without the key in the settings the member is still there, and can still get a link.
    monkeypatch.delenv("CF_API_KEYS")
    get_settings.cache_clear()
    assert cli_main(["members", "link", "ada@example.com"]) == 0
    assert cli_main(["members", "list"]) == 0
    assert "not in CF_API_KEYS" in " ".join(capsys.readouterr().out.split())


def test_the_only_data_that_is_there_is_taken_without_a_question(
    command_line: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("fastapi")
    with contextlib.closing(sqlite3.connect(command_line)) as conn, conn:
        conn.execute("DELETE FROM campaigns WHERE org_id = 'local'")
    monkeypatch.setenv("CF_API_KEYS", KEY)
    assert cli_main(["members", "add-owner", "Ada", "ada@example.com"]) == 0
    assert "of the 1 campaigns of key 1" in " ".join(capsys.readouterr().out.split())


def test_forget_deletes_the_members_and_says_so(
    command_line: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli_main(["memory", "forget"]) == 1
    assert "members" not in capsys.readouterr().out
    assert cli_main(["members", "add-owner", "Ada", "ada@example.com"]) == 0
    capsys.readouterr()
    assert cli_main(["memory", "forget"]) == 1
    assert "1 members of the team" in " ".join(capsys.readouterr().out.split())
    assert cli_main(["memory", "forget", "--yes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["members"] == 1
    assert cli_main(["members", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []


@pytest.mark.parametrize("address", ["forge.example.com", "ftp://x", "https://x/?a=b"])
def test_an_address_that_no_link_can_start_with(command_line: Path, address: str) -> None:
    with pytest.raises(SystemExit):
        cli_main(["members", "add-owner", "Ada", "ada@example.com", "--address", address])
