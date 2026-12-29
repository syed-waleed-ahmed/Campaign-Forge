"""What people's edits and approvals say about the agents, the critic and a brand (ADR-067)."""

from __future__ import annotations

import contextlib
import itertools
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.agents.schemas import EMAIL_KIND, PLAN_KIND
from campaign_forge.domain import Artifact, ProducedBy, Scope
from campaign_forge.domain.brand import MAX_TERMS, BrandProfile
from campaign_forge.domain.campaign import (
    BriefDraft,
    Campaign,
    ContentItem,
    ContentVersion,
    VersionOrigin,
)
from campaign_forge.exceptions import ConflictError, InvalidEditError, NotFoundError
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.orchestration import default_registry
from campaign_forge.services import LearningService
from campaign_forge.services.brands import BrandService
from campaign_forge.services.kept import Kept, compare_words, corrections, words_of
from campaign_forge.services.learning import MIN_SAMPLE, CriticRow, LearningReport, WritingRow
from campaign_forge.services.phrases import MAX_SUGGESTIONS, MIN_TEXTS
from campaign_forge.storage import (
    MIGRATIONS,
    CampaignStore,
    CriticVerdict,
    Database,
    LearningStore,
    Output,
    ReviewStore,
)

from .test_campaigns import ME, OTHER, _generate, _new, _platform

BRIEF = BriefDraft(product_name="EcoSip", product_description="A bottle.", channels=["email"])
#: Every campaign here is written for it, unless a test says otherwise.
BRAND = BrandProfile(name="EcoSip", voice="plain", preferred_terms=["cold brew"])
CRITIC = f"critic@{default_registry().spec('critic').prompt_version}"


# --------------------------------------------------------------------------- #
# What is left of a text
# --------------------------------------------------------------------------- #
def _kept(before: Any, after: Any, *corrected: tuple[Any, Any]) -> Kept:
    def data(value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else {"body": value}

    steps = corrections((data(a), data(b)) for a, b in corrected)
    return compare_words(data(before), data(after), steps)


def _taken_out(kept: Kept) -> list[str]:
    return [" ".join(word.text for word in piece) for piece in kept.removed]


def test_words_are_counted_and_not_punctuation() -> None:
    before = "Pack it. Don't wait: it's a well-made bottle!"
    same = _kept(before, "pack it - don\u2019t wait, It's a well-made bottle")
    assert (same.words, same.kept, same.added) == (8, 8, 0)
    assert same.unchanged and same.alike == 1.0
    changed = _kept("Our groundbreaking bottle keeps tea hot", "Our bottle keeps your tea hot")
    assert (changed.words, changed.kept, changed.added) == (6, 5, 1)
    assert not changed.unchanged
    assert _taken_out(changed) == ["groundbreaking"]


def test_added_words_make_two_texts_less_alike() -> None:
    longer = _kept("one two three four five", "one two three four five six seven eight nine ten")
    assert longer.kept == longer.words == 5
    assert not longer.unchanged
    assert longer.alike == 0.5
    assert _kept("", "").alike == 1.0


def test_items_that_moved_are_no_change() -> None:
    first, second = {"subject": "Hello", "body": "One text"}, {"subject": "Bye", "body": "Another"}
    kept = _kept({"emails": [first, second]}, {"emails": [second, first]})
    assert kept.unchanged and kept.words == 5
    gone = _kept({"emails": [first, second]}, {"emails": [second]})
    assert (gone.words, gone.kept, gone.added) == (5, 2, 0)


def test_what_code_writes_does_not_count() -> None:
    before = {"send_day": 1, "platform": "Instagram", "warnings": ["Too long"], "body": "Hello"}
    after = {"send_day": 4, "platform": "Facebook", "warnings": [], "body": "Hello"}
    kept = _kept(before, after)
    assert kept.unchanged and kept.words == 1


def test_a_value_from_the_fact_sheet_is_no_rewriting() -> None:
    old, new = "Yours for 49.00 EUR this week", "Yours for 39.00 EUR this week"
    assert not _kept(old, new).unchanged
    assert _kept(old, new, (old, new)).unchanged
    # The rest of the edit still counts.
    edited = _kept(old, "Get it for 39.00 EUR today", (old, new))
    assert _taken_out(edited) == ["Yours", "this week"]
    assert (edited.words, edited.kept, edited.added) == (7, 4, 3)
    # Next to a changed word, the value is still a correction.
    beside = _kept("Only 49 EUR", "Now 39 EUR", ("Only 49 EUR", "Only 39 EUR"))
    assert _taken_out(beside) == ["Only"]
    assert (beside.kept, beside.added) == (2, 1)


def test_a_correction_in_one_field_says_nothing_about_the_others() -> None:
    before = {"subject": "Hello", "body": "Now 49 EUR, not 59 EUR"}
    after = {"subject": "Hello", "body": "Now 39 EUR, not 59 EUR"}
    assert _kept(before, after, (before, after)).unchanged
    edited = _kept(before, {**after, "subject": "Goodbye"}, (before, after))
    assert (edited.kept, edited.added) == (6, 1)
    # Both words in one piece: the corrected one splits what the person took out.
    long = _kept("Only 49 EUR today", "Come in: 39 now", ("49 EUR", "39 EUR"))
    assert _taken_out(long) == ["Only", "EUR today"]


def test_a_value_that_was_corrected_twice_is_no_rewriting() -> None:
    one, two, three = "It costs 49 EUR", "It costs 39 EUR", "It costs 35 EUR"
    assert _kept(one, three, (one, two), (two, three)).unchanged
    assert not _kept(one, three, (one, two)).unchanged


def test_only_words_of_a_sentence_can_be_part_of_a_phrase() -> None:
    text = "Hi [First name], see https://a.example/tea or \u201cunlock\u201d **your** 24-hour day."
    plain = [word.text for word in words_of(text) if word.plain]
    assert plain == ["Hi", "see", "or", "unlock", "your", "day"]
    assert [word.joined for word in words_of("one two, three")] == [False, True, False]


# --------------------------------------------------------------------------- #
# Campaigns with versions
# --------------------------------------------------------------------------- #
class Desk:
    """Campaigns as people and agents leave them, without a run."""

    def __init__(self, database: Database, *, simulated: bool = False) -> None:
        self.database = database
        self.store = CampaignStore(database)
        self.reviews = ReviewStore(database)
        self.memory = SqliteMemoryStore()
        self.memory.save_brand(ME, BRAND)
        self.brands = BrandService(self.memory, self.store)
        self.learning = LearningService(
            LearningStore(database),
            default_registry(),
            self.brands,
            self.store,
            simulated=lambda: simulated,
        )
        self._numbers = itertools.count(1)

    def close(self) -> None:
        self.memory.close()

    def brand(self) -> BrandProfile:
        return self.memory.stored_brand(ME, "ecosip").profile

    def rewrite_brand(self, **values: Any) -> None:
        profile = self.brand().model_copy(update=values)
        self.brands.change(ME, "ecosip", profile, base=self.brand().fingerprint())

    def campaign(
        self, scope: Scope = ME, brief: BriefDraft = BRIEF, brand: str | None = "ecosip"
    ) -> Campaign:
        name = f"Campaign {next(self._numbers)}"
        return self.store.create(
            scope, name=name, workflow="email-sequence", brief=brief, brand_id=brand
        )

    def write(
        self,
        text: str | dict[str, Any],
        *,
        campaign: Campaign | None = None,
        scope: Scope = ME,
        kind: str = EMAIL_KIND,
        agent: str = "email_marketing",
        prompt: str = "2",
        provider: str = "groq",
        passed: bool | None = None,
        critic: str = CRITIC,
        key: str | None = None,
    ) -> ContentItem:
        """An agent writes a text, as the next version of the campaign's one."""
        campaign = campaign or self.campaign(scope)
        number = next(self._numbers)
        artifact = Artifact(
            kind=kind,
            data=text if isinstance(text, dict) else {"body": text},
            produced_by=ProducedBy(
                agent_id=agent, prompt_version=prompt, provider=provider, model=f"{provider}-1"
            ),
        )
        verdict = None if passed is None else CriticVerdict(critic, passed)
        revision = self.store.get(scope, campaign.id).revision
        run = self.store.link_run(
            scope, campaign.id, f"run-{number}", revision=revision, status="starting"
        )
        output = Output("text", artifact, verdict, key)
        self.store.adopt(scope, run, [output], status="completed", settled=True)
        items = [item for item, _ in self.store.items(scope, campaign.id)]
        return next(item for item in items if item.kind == kind)

    def change(
        self,
        item: ContentItem,
        text: str | dict[str, Any],
        origin: VersionOrigin = VersionOrigin.EDITED,
        *,
        scope: Scope = ME,
    ) -> ContentVersion:
        newest = self.store.version(scope, item)
        artifact = Artifact(
            kind=item.kind,
            data=text if isinstance(text, dict) else {"body": text},
            produced_by=ProducedBy(agent_id="human", agent_version="edit"),
        )
        return self.store.add_version(
            scope, item, artifact, base=newest.number, origin=origin, source=newest
        )

    def restore(self, item: ContentItem, number: int, *, run_id: str | None = None) -> None:
        source = self.store.version(ME, item, number)
        self.store.add_version(
            ME,
            item,
            source.artifact,
            base=self.store.version(ME, item).number,
            origin=VersionOrigin.RESTORED,
            source=source,
            run_id=run_id,
        )

    def approve(self, item: ContentItem, scope: Scope = ME) -> None:
        newest = self.store.version(scope, item).number
        self.reviews.approve(
            scope, item.campaign_id, item.id, version=newest, brief=BRIEF, settings=BRIEF.digest()
        )

    def report(self, scope: Scope = ME) -> LearningReport:
        return self.learning.report(scope)

    def writing(self) -> WritingRow:
        (row,) = self.report().writing
        return row

    def judged(self) -> CriticRow:
        (row,) = self.report().critic
        return row


@pytest.fixture
def database() -> Iterator[Database]:
    with contextlib.closing(Database()) as opened:
        yield opened


@pytest.fixture
def desk(database: Database) -> Iterator[Desk]:
    with contextlib.closing(Desk(database)) as opened:
        yield opened


# --------------------------------------------------------------------------- #
# How much was kept
# --------------------------------------------------------------------------- #
def test_the_share_comes_with_its_counts_and_only_with_enough_texts(desk: Desk) -> None:
    for _ in range(MIN_SAMPLE - 1):
        desk.approve(desk.write("one two three four five"))
    row = desk.writing()
    assert (row.approved, row.unchanged, row.words, row.kept) == (9, 9, 45, 45)
    assert row.share is None
    edited = desk.write("one two three four five")
    desk.change(edited, "one two three")
    desk.approve(edited)
    row = desk.writing()
    assert (row.agent, row.prompt_version, row.models) == ("Email marketing", "2", {"groq-1"})
    assert (row.approved, row.unchanged, row.words, row.kept) == (10, 9, 50, 48)
    assert row.share == 48 / 50


def test_every_agent_and_prompt_version_has_its_own_row(desk: Desk) -> None:
    for prompt in ("2", "10", "10", "9"):
        desk.approve(desk.write("Hello", prompt=prompt))
    desk.approve(desk.write("Hello", agent="from_a_plugin_that_is_gone", prompt="b"))
    rows = [(row.agent, row.prompt_version, row.approved) for row in desk.report().writing]
    assert rows == [
        ("Email marketing", "10", 2),
        ("Email marketing", "9", 1),
        ("Email marketing", "2", 1),
        ("from_a_plugin_that_is_gone", "b", 1),
    ]


def test_a_text_without_a_decision_says_nothing(desk: Desk) -> None:
    item = desk.write("one two")
    desk.change(item, "three four")
    assert desk.report() == LearningReport((), ())
    desk.approve(item)
    assert desk.writing().kept == 0
    desk.reviews.withdraw(ME, item.campaign_id, item.id, version=2)
    assert desk.report().writing == ()


def test_what_counts_is_the_last_approved_version(desk: Desk) -> None:
    item = desk.write("one two three four")
    desk.approve(item)
    desk.change(item, "one two three")
    desk.approve(item)
    desk.change(item, "one")  # nobody has approved this yet
    row = desk.writing()
    assert (row.approved, row.unchanged, row.words, row.kept) == (1, 0, 4, 3)


def test_a_correction_between_two_edits_is_not_the_agents_fault(desk: Desk) -> None:
    item = desk.write("Our groundbreaking bottle for 49 EUR and nothing more")
    desk.change(item, "Our bottle for 49 EUR and nothing more")
    desk.change(item, "Our bottle for 39 EUR and nothing more", VersionOrigin.CORRECTED)
    desk.approve(item)
    row = desk.writing()
    assert (row.words, row.kept, row.unchanged) == (9, 8, 0)
    other = desk.write("It costs 49 EUR", prompt="3")
    desk.change(other, "It costs 39 EUR", VersionOrigin.CORRECTED)
    desk.approve(other)
    assert [row.unchanged for row in desk.report().writing] == [1, 0]


def test_a_restored_version_continues_the_story_of_its_own_text(desk: Desk) -> None:
    item = desk.write("one two three four", prompt="1")
    desk.change(item, "one two three")
    desk.write("five six", campaign=desk.store.get(ME, item.campaign_id), prompt="2")
    desk.restore(item, 2)
    desk.change(item, "one two")
    desk.approve(item)
    row = desk.writing()  # nothing about the text of prompt version 2
    assert (row.prompt_version, row.words, row.kept) == ("1", 4, 2)
    # A person who goes back to what the agent wrote has changed nothing.
    desk.restore(item, 1, run_id="run-9")
    desk.approve(item)
    assert desk.writing().unchanged == 1


def test_a_text_that_was_copied_has_no_author_here(desk: Desk) -> None:
    """The first version of a copied campaign is a person's, whatever its origin is called."""
    item = desk.write("one two")
    with desk.database.write() as conn:
        conn.execute("DROP TRIGGER content_versions_are_final")
        conn.execute("UPDATE content_versions SET origin = 'edited'")
    desk.change(item, "one")
    desk.approve(item)
    assert desk.report().writing == ()


def test_a_text_that_a_person_changed_in_its_run_is_not_the_agents(desk: Desk) -> None:
    desk.approve(desk.write("one two", agent="human"))
    assert desk.report().writing == ()


def test_the_plan_is_not_counted(desk: Desk) -> None:
    """Nobody publishes or approves it."""
    campaign = desk.campaign()
    for _ in range(2):
        desk.write("one", campaign=campaign, kind=PLAN_KIND, key="same")
    assert desk.report().writing == ()


def test_a_text_that_was_written_again_is_counted_apart(desk: Desk) -> None:
    item = desk.write("one two", key="same")
    campaign = desk.store.get(ME, item.campaign_id)
    desk.write("one two", campaign=campaign, key="same")
    desk.write("one two", campaign=campaign, key="another brief")
    row = desk.writing()
    # The second one was written again for another brief, which is no judgement.
    assert (row.approved, row.again, row.words) == (0, 1, 0)
    desk.restore(item, 1)
    desk.approve(item)
    row = desk.writing()
    assert (row.approved, row.again) == (1, 0)


def test_texts_of_the_demo_count_only_in_the_demo(database: Database, desk: Desk) -> None:
    desk.approve(desk.write("one two", provider="fake"))
    desk.approve(desk.write("one two three"))
    assert desk.writing().words == 3
    with contextlib.closing(Desk(database, simulated=True)) as demo:
        assert demo.writing().words == 2


def test_another_tenant_sees_nothing(desk: Desk) -> None:
    desk.approve(desk.write("one two", passed=True))
    theirs = desk.write("one", scope=OTHER, passed=True)
    assert desk.report(OTHER) == LearningReport((), ())
    desk.approve(theirs, OTHER)
    assert [row.words for row in desk.report(OTHER).writing] == [1]
    assert [row.words for row in desk.report(ME).writing] == [2]


# --------------------------------------------------------------------------- #
# The critic
# --------------------------------------------------------------------------- #
LONG = " ".join(f"word{n}" for n in range(20))


def _decide(desk: Desk, passed: bool, decision: str, times: int = 1, **values: Any) -> None:
    for number in range(times):
        key = f"{decision}-{number}"
        item = desk.write(LONG, passed=passed, key=key, **values)
        if decision == "again":
            desk.write(LONG, campaign=desk.store.get(ME, item.campaign_id), key=key)
            continue
        if decision == "tweaked":
            desk.change(item, LONG.replace("word3 ", ""))
        elif decision == "rewritten":
            desk.change(item, " ".join(LONG.split()[:15]))
        desk.approve(item)


def test_the_critic_is_compared_with_what_the_person_did(desk: Desk) -> None:
    _decide(desk, True, "kept", 2)
    _decide(desk, True, "tweaked")  # one word of 20 is no disagreement
    _decide(desk, True, "rewritten")
    _decide(desk, True, "again")
    _decide(desk, False, "kept")
    _decide(desk, False, "rewritten")
    _decide(desk, False, "again", 2)
    row = desk.judged()
    assert row.title == "Email sequence"
    assert (row.passed_kept, row.passed_changed) == (3, 2)
    assert (row.failed_kept, row.failed_changed) == (1, 3)
    assert (row.texts, row.disagreements, row.often) == (9, 3, None)
    _decide(desk, True, "kept")
    assert desk.judged().often is False


def test_more_than_half_is_often(desk: Desk) -> None:
    _decide(desk, True, "kept", 5)
    _decide(desk, True, "rewritten", 5)
    assert desk.judged().often is False
    _decide(desk, False, "kept")
    row = desk.judged()
    assert (row.disagreements, row.texts, row.often) == (6, 11, True)


def test_only_the_critic_of_today_counts(desk: Desk) -> None:
    _decide(desk, True, "rewritten", critic="critic@1")
    _decide(desk, True, "rewritten", critic="from_a_plugin@1")
    assert desk.report().critic == ()
    desk.approve(desk.write("nobody judged this"))
    assert desk.report().critic == ()
    assert desk.report().writing[0].approved == 3


# --------------------------------------------------------------------------- #
# Suggestions for a brand
# --------------------------------------------------------------------------- #
BODY = "Our {word} bottle keeps the tea hot for the whole day and it is easy to clean in the sink."


def _edit_out(
    desk: Desk, word: str, times: int = MIN_TEXTS, *, body: str = BODY, **values: Any
) -> list[ContentItem]:
    """A person takes ``word`` out of so many texts, each of another campaign."""
    items = []
    for _ in range(times):
        item = desk.write(body.format(word=word), **values)
        desk.change(item, " ".join(body.replace("{word}", "").split()))
        desk.approve(item)
        items.append(item)
    return items


def _terms(desk: Desk) -> list[str]:
    return [found.term for found in desk.learning.suggestions(ME, "ecosip").suggestions]


def test_a_word_that_is_always_taken_out_is_suggested(desk: Desk) -> None:
    items = _edit_out(desk, "groundbreaking", 3)
    view = desk.learning.suggestions(ME, "ecosip")
    assert (view.edited, view.needed, view.suggestions) == (3, MIN_TEXTS, ())
    items += _edit_out(desk, "Groundbreaking", 1)
    view = desk.learning.suggestions(ME, "ecosip")
    (found,) = view.suggestions
    assert (view.edited, found.term) == (4, "groundbreaking")
    assert (found.texts, found.seen_in, found.campaigns) == (4, 4, 4)
    # Where to look, and no copy of the text.
    newest = found.examples[0]
    assert (newest.campaign_id, newest.item_id) == (items[-1].campaign_id, items[-1].id)
    assert (newest.campaign, newest.title) == ("Campaign 7", "Email sequence")
    assert (newest.generated, newest.approved) == (1, 2)
    assert desk.brand().banned_terms == []


def test_a_phrase_is_suggested_as_a_whole(desk: Desk) -> None:
    _edit_out(desk, "best in class")
    assert _terms(desk) == ["best in class"]
    _edit_out(desk, "best", 2)  # now the word alone is what they have in common
    assert _terms(desk) == ["best"]


def test_a_word_that_often_stays_is_not_suggested(desk: Desk) -> None:
    _edit_out(desk, "clever")
    desk.approve(desk.write(BODY.format(word="clever")))
    assert _terms(desk) == ["clever"]  # 4 of 5
    desk.approve(desk.write(BODY.format(word="clever")))
    assert _terms(desk) == []


def test_a_text_that_was_written_again_is_no_evidence(desk: Desk) -> None:
    _edit_out(desk, "clever", MIN_TEXTS - 1)
    item = desk.write(BODY.format(word="clever"), key="same")
    desk.write(BODY.format(word="good"), campaign=desk.store.get(ME, item.campaign_id), key="same")
    view = desk.learning.suggestions(ME, "ecosip")
    assert (view.edited, view.suggestions) == (MIN_TEXTS - 1, ())


def test_a_phrase_that_is_too_long_for_a_term_is_not_suggested(desk: Desk) -> None:
    word = "pneumonoultramicroscopicsilicovolcanoconiosis"
    _edit_out(desk, f"{word} {word}s")
    assert max(map(len, _terms(desk))) <= 60


def test_one_campaign_is_not_a_habit(desk: Desk) -> None:
    campaign = desk.campaign()
    for _ in range(MIN_TEXTS):
        item = desk.write(BODY.format(word="clever"), campaign=campaign)
        desk.change(item, BODY.format(word="good"))
        desk.approve(item)
    assert desk.learning.suggestions(ME, "ecosip").edited == MIN_TEXTS
    assert _terms(desk) == []


@pytest.mark.parametrize(
    "word",
    [
        "49",
        "[clever]",
        "https://eco.example",
        "bottled",  # in the brief
        "cold brew",  # a preferred term
        "ecosip",  # the name of the brand
    ],
)
def test_what_is_no_choice_of_words_is_not_suggested(desk: Desk, word: str) -> None:
    brief = BRIEF.model_copy(update={"product_description": "A bottled tea."})
    for _ in range(MIN_TEXTS):
        item = desk.write(BODY.format(word=word), campaign=desk.campaign(brief=brief))
        desk.change(item, BODY.replace("{word} ", ""))
        desk.approve(item)
    assert _terms(desk) == []


def test_a_correction_or_a_rewritten_text_is_no_evidence(desk: Desk) -> None:
    for _ in range(MIN_TEXTS):
        corrected = desk.write(BODY.format(word="spring"))
        desk.change(corrected, BODY.format(word="summer"), VersionOrigin.CORRECTED)
        desk.approve(corrected)
        rewritten = desk.write(BODY.format(word="clever"))
        desk.change(rewritten, "Something else entirely, by hand.")
        desk.approve(rewritten)
    assert _terms(desk) == []


@pytest.mark.parametrize("origin", [VersionOrigin.REFINED, VersionOrigin.VARIATION])
def test_what_the_model_changed_on_request_is_a_change_but_no_evidence(
    desk: Desk, origin: VersionOrigin
) -> None:
    for _ in range(MIN_SAMPLE):
        item = desk.write(BODY.format(word="clever"))
        desk.change(item, BODY.replace("{word} ", ""), origin)
        desk.approve(item)
    row = desk.writing()
    assert (row.agent_id, row.approved, row.unchanged) == ("email_marketing", MIN_SAMPLE, 0)
    # The person did not choose these words, so they say nothing about the word that went.
    view = desk.learning.suggestions(ME, "ecosip")
    assert (view.edited, view.suggestions) == (0, ())


def test_a_rejected_suggestion_does_not_come_back(desk: Desk) -> None:
    _edit_out(desk, "best in class")
    view = desk.learning.answer(ME, "ecosip", "Best in class", accept=False)
    # Not in another shape either: "class" and "best in" have the same evidence.
    assert view.suggestions == ()
    _edit_out(desk, "best in class", 2)
    assert _terms(desk) == []
    # With evidence of its own, a word of the phrase is another question.
    _edit_out(desk, "best", 1)
    assert _terms(desk) == ["best"]
    desk.learning.answer(ME, "ecosip", "best", accept=False)
    _edit_out(desk, "best offer")
    assert _terms(desk) == []
    _edit_out(desk, "offer", 1)
    assert _terms(desk) == ["offer"]
    assert desk.brand().banned_terms == []


def test_an_accepted_suggestion_becomes_a_banned_term(desk: Desk) -> None:
    _edit_out(desk, "groundbreaking")
    assert desk.learning.answer(ME, "ecosip", "groundbreaking", accept=True).suggestions == ()
    assert desk.brand().banned_terms == ["groundbreaking"]
    # Who takes it out of the brand again has decided too.
    desk.rewrite_brand(banned_terms=[])
    assert _terms(desk) == []


def test_only_what_is_suggested_can_be_answered(desk: Desk) -> None:
    _edit_out(desk, "groundbreaking")
    for term in ("clever", "!"):
        with pytest.raises(ConflictError, match="not suggested any more"):
            desk.learning.answer(ME, "ecosip", term, accept=True)
    for scope, brand in ((OTHER, "ecosip"), (ME, "another")):
        with pytest.raises(NotFoundError):
            desk.learning.answer(scope, brand, "groundbreaking", accept=False)
    assert _terms(desk) == ["groundbreaking"]


def test_a_brand_with_too_many_banned_words_says_so(desk: Desk) -> None:
    _edit_out(desk, "groundbreaking")
    full = [f"term {number}" for number in range(MAX_TERMS)]
    desk.rewrite_brand(banned_terms=full)
    with pytest.raises(InvalidEditError, match="which is the limit"):
        desk.learning.answer(ME, "ecosip", "groundbreaking", accept=True)
    assert _terms(desk) == ["groundbreaking"]


def test_only_the_texts_of_the_brand_count(desk: Desk) -> None:
    for brand in (None, "another"):
        for _ in range(MIN_TEXTS):
            item = desk.write(BODY.format(word="clever"), campaign=desk.campaign(brand=brand))
            desk.change(item, BODY.replace("{word} ", ""))
            desk.approve(item)
    assert desk.learning.suggestions(ME, "ecosip").edited == 0
    _edit_out(desk, "groundbreaking")
    assert _terms(desk) == ["groundbreaking"]
    # The campaigns know the brand by its key, which a new name does not change.
    desk.rewrite_brand(name="Cold and Co")
    assert _terms(desk) == ["groundbreaking"]


@pytest.mark.parametrize("by_name", [True, False], ids=["by its name", "by its key"])
def test_a_deleted_brand_takes_its_answers_with_it(tmp_path: Path, by_name: bool) -> None:
    """The next brand with this name gets the same key, and has nothing to do with them."""
    path = tmp_path / "campaign_forge.db"
    with (
        contextlib.closing(Database(path)) as database,
        contextlib.closing(SqliteMemoryStore(path)) as memory,
    ):
        store = LearningStore(database)
        brands = [(ME, "ecosip"), (ME, "teapot"), (OTHER, "ecosip")]
        for scope, brand_id in brands:
            name = {"ecosip": "EcoSip", "teapot": "Teapot"}[brand_id]
            assert (
                memory.create_brand(scope, BRAND.model_copy(update={"name": name})).id == brand_id
            )
            store.answer(scope, brand_id, ["clever"])
        if by_name:  # the command line and the Streamlit app
            memory.delete_brand(ME, "EcoSip")
        else:
            memory.remove_brand(ME, "ecosip")
        assert [len(store.answered(*brand)) for brand in brands] == [0, 1, 1]
        assert memory.create_brand(ME, BRAND).id == "ecosip"
        assert store.answered(ME, "ecosip") == frozenset()


def test_a_few_suggestions_at_a_time(desk: Desk) -> None:
    for word in ("clever", "smart", "modern", "stylish", "trendy", "fancy"):
        _edit_out(desk, word)
    assert len(_terms(desk)) == MAX_SUGGESTIONS


def test_no_phrase_is_stored(desk: Desk) -> None:
    _edit_out(desk, "groundbreaking")
    desk.learning.answer(ME, "ecosip", "groundbreaking", accept=False)
    with desk.database.read() as conn:
        (row,) = conn.execute("SELECT * FROM answered_suggestions").fetchall()
    assert "groundbreaking" not in " ".join(map(str, tuple(row)))
    assert desk.learning._store.answered(OTHER, "ecosip") == frozenset()
    desk.store.delete_scope(ME)
    with desk.database.read() as conn:
        assert conn.execute("SELECT count(*) FROM answered_suggestions").fetchone()[0] == 0


# --------------------------------------------------------------------------- #
# From a run to the numbers
# --------------------------------------------------------------------------- #
def test_a_run_leaves_what_the_comparison_needs(tmp_path: Path) -> None:
    platform = _platform(tmp_path)
    try:
        campaign_id = _new(platform, workflow="full-campaign")
        texts = {c.item.name: c for c in _generate(platform, campaign_id).content}
        copy = texts["copy"]
        _generate(platform, campaign_id, only="copy")
        platform.launch.approve(ME, campaign_id, copy.item.id, version=2)
        email = texts["email"]
        data = {**email.version.artifact.data}
        data["emails"] = [{**data["emails"][0], "body": "Come and see."}, *data["emails"][1:]]
        platform.campaigns.edit(ME, campaign_id, email.item.id, base=1, data=data)
        platform.launch.approve(ME, campaign_id, email.item.id, version=2)
        report = platform.learning.report(ME)
    finally:
        platform.close()
    rows = {row.agent_id: row for row in report.writing}
    assert set(rows) == {"copywriter", "email_marketing"}
    assert (rows["copywriter"].approved, rows["copywriter"].again) == (1, 1)
    assert rows["copywriter"].unchanged == 1
    assert 0 < rows["email_marketing"].kept < rows["email_marketing"].words
    judged = {row.title: row for row in report.critic}
    assert (judged["Core copy"].texts, judged["Core copy"].disagreements) == (2, 1)


def test_an_approved_copy_of_a_text_is_no_decision(tmp_path: Path) -> None:
    platform = _platform(tmp_path)
    try:
        campaign_id = _new(platform)
        for _ in range(2):  # written again for the same input
            view = _generate(platform, campaign_id, only="email")
        (email,) = [c for c in view.content if c.item.name == "email"]
        platform.launch.approve(ME, campaign_id, email.item.id, version=2)
        before = platform.learning.report(ME)
        copy = platform.manager.duplicate(ME, campaign_id, texts=True)
        texts = platform.campaigns._store.items(ME, copy.id)
        ((item, version),) = [text for text in texts if text[0].name == "email"]
        assert version.origin is VersionOrigin.COPIED
        with platform._database.read() as conn:
            (row,) = conn.execute(
                "SELECT critic, critic_passed, request_key FROM content_versions WHERE item_id = ?",
                (item.id,),
            ).fetchall()
        assert tuple(row) == (None, None, None)
        platform.launch.approve(ME, copy.id, item.id, version=1)
        assert platform.learning.report(ME) == before
        # What an agent writes in the copy counts as always.
        _generate(platform, copy.id, only="email")
        platform.launch.approve(ME, copy.id, item.id, version=2)
        after = platform.learning.report(ME)
    finally:
        platform.close()
    assert [(row.approved, row.again) for row in before.writing] == [(1, 1)]
    assert [(row.approved, row.again) for row in after.writing] == [(2, 1)]
    assert [row.texts for row in (*before.critic, *after.critic)] == [2, 3]


def test_a_database_from_before_is_upgraded_with_its_texts(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(m for m in MIGRATIONS if m.number < 8)
    artifact = Artifact(
        kind=EMAIL_KIND,
        data={"body": "one two"},
        produced_by=ProducedBy(agent_id="email_marketing", prompt_version="1"),
    )
    with contextlib.closing(Database(path, migrations=earlier)) as old, old.write() as conn:
        mine = {"org_id": ME.org_id, "user_id": ME.user_id}
        when = {"created_at": "2026-12-01T10:00:00+00:00"}
        _insert(
            conn,
            "campaigns",
            id="cmp-1",
            name="Summer",
            workflow="email-sequence",
            status="planned",
            brief_json=BRIEF.model_dump_json(),
            skip_steps_json="[]",
            revision=1,
            updated_at=when["created_at"],
            **mine,
            **when,
        )
        _insert(
            conn,
            "content_items",
            id="itm-1",
            campaign_id="cmp-1",
            name="email",
            kind=EMAIL_KIND,
            **mine,
            **when,
        )
        for number in (1, 2):
            _insert(
                conn,
                "content_versions",
                item_id="itm-1",
                number=number,
                artifact_json=artifact.model_dump_json(),
                origin="generated",
                brief_digest=BRIEF.digest(),
                simulated=0,
                note="",
                **mine,
                **when,
            )
        _insert(
            conn,
            "approvals",
            item_id="itm-1",
            number=2,
            campaign_id="cmp-1",
            brief_digest=BRIEF.digest(),
            brief_json=BRIEF.model_dump_json(),
            approved_at=when["created_at"],
            **mine,
        )
    with (
        contextlib.closing(Database(path)) as database,
        contextlib.closing(Desk(database)) as desk,
    ):
        report = desk.report()
        ((_, newest),) = CampaignStore(database).items(ME, "cmp-1")
    assert newest.artifact.data == {"body": "one two"}
    # The approved text counts. Nobody knows what the critic said, or whether number 2 was
    # written for the same input as number 1, so neither is guessed.
    ((row,), critic) = report.writing, report.critic
    assert (row.approved, row.again, row.words) == (1, 0, 2)
    assert critic == ()


def _insert(conn: sqlite3.Connection, table: str, **values: Any) -> None:
    names, marks = ", ".join(values), ", ".join("?" * len(values))
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(values.values()))
