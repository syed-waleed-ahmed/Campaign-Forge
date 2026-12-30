"""Results from Google Analytics in a campaign: look, accept, and what is left out."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.performance import Limit
from campaign_forge.exceptions import (
    ConfigurationError,
    ConflictError,
    NotFoundError,
    TooManyQuestionsError,
)
from campaign_forge.services import Platform
from campaign_forge.services import results_sources as sources_module
from campaign_forge.services.results_ga4 import LeftOut, VisitsPreview
from campaign_forge.services.results_sources import Asked, Questions, Quota, ResultSources
from campaign_forge.tools.google_analytics import GoogleAnalytics
from tests import campaign_data
from tests.campaign_data import ME, OTHER
from tests.fake_google import NOW, PROPERTY, FakeGoogle, Pauses, account

DECEMBER = Asked(date(2026, 12, 1), date(2026, 12, 20))
#: "Summer sale" is the campaign of the tests.
VISITS = [
    ("2026-12-02", "summer-sale", "ads-1-v1", 40, 3),
    ("2026-12-02", "Summer-Sale", "ADS-1-V1", 2, 1),
    ("2026-12-02", "summer-sale", "ads-2-v1", 10, 0),
    ("2026-12-03", "summer-sale", "email-1-v1", 5, 2.5),
    ("2026-12-03", "summer-sale", "ads-9-v1", 4, 0),  # there are two ads
    ("2026-12-03", "summer-sale", "ads-1-v7", 3, 0),  # and one version
    ("2026-12-03", "summer-sale", "banner", 6, 0),
    ("2026-12-03", "summer-sale", "", 8, 1),
    ("2026-12-03", "winter-sale", "ads-1-v1", 70, 9),
    ("2026-12-03", "", "ads-2-v1", 1, 0),
    ("2026-12-03", "winter-sale", "banner", 500, 9),  # not a link of this program
]


class Clock:
    now = NOW

    def __call__(self) -> float:
        return self.now


def _client(google: FakeGoogle, clock: Clock) -> GoogleAnalytics:
    return GoogleAnalytics(
        PROPERTY, account, transport=google.transport, clock=clock, sleep=Pauses().sleep
    )


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle(VISITS)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def platform(tmp_path: Path, google: FakeGoogle, clock: Clock) -> Iterator[Platform]:
    built = campaign_data.platform(tmp_path, google_analytics=_client(google, clock))
    source = built.result_sources._sources["ga4"]
    source._clock = built.result_sources._held.clock = clock
    yield built
    built.close()


@pytest.fixture
def sources(platform: Platform) -> ResultSources:
    return platform.result_sources


@pytest.fixture
def campaign(platform: Platform) -> str:
    return campaign_data.campaign(platform)


def _look(
    sources: ResultSources, campaign: str, asked: Asked = DECEMBER, scope: Scope = ME
) -> VisitsPreview:
    seen = sources.look(scope, campaign, "ga4", asked)
    assert isinstance(seen, VisitsPreview)
    return seen


def _count(sources: ResultSources, clock: Clock, *, tenant: int, server: int) -> None:
    """Count the requests from now on, with these limits."""
    quota = Quota(tenant, server)
    sources._questions["ga4"] = Questions("Google Analytics", quota, clock=clock)


def _save(sources: ResultSources, campaign: str, asked: Asked = DECEMBER) -> str:
    seen = _look(sources, campaign, asked)
    return sources.save(ME, campaign, "ga4", asked, seen.fingerprint).id


# --------------------------------------------------------------------------- #
# Look
# --------------------------------------------------------------------------- #
def test_only_visits_of_a_text_of_this_campaign_are_taken(
    platform: Platform, sources: ResultSources, campaign: str
) -> None:
    seen = _look(sources, campaign)
    # The same link written in two ways is one row.
    assert [(r.day.day, r.channel, r.tag, r.visits, r.key_events) for r in seen.found.rows] == [
        (2, "Facebook", "ads-1-v1", 42, 4),
        (2, "Google Search", "ads-2-v1", 10, 0),
        (3, "Email", "email-1-v1", 5, 2.5),
    ]
    assert seen.found.left_out == (
        LeftOut("unknown_text", 13, ("banner", "ads-9-v1", "ads-1-v7")),
        LeftOut("no_text", 8),
        LeftOut("other_campaign", 71, ("winter-sale",)),
    )
    assert seen.found.asked.link_names == ("summer-sale",)
    assert [(c.name, c.visits) for c in seen.channels] == [
        ("Email", 5),
        ("Facebook", 42),
        ("Google Search", 10),
    ]
    assert seen.total is not None
    assert (seen.total.visits, seen.total.key_events, seen.total.clicks) == (57, 6.5, None)
    assert [(t.tag, t.part.label) for t in seen.texts] == [
        ("ads-1-v1", "Cold for 24 hours"),
        ("ads-2-v1", "Cold water all day"),
        ("email-1-v1", "Letter 1"),
    ]
    # Without a key for the API, nobody else uses this server.
    assert (seen.replaced, seen.same, seen.namesakes, seen.shared) == (0, None, (), False)
    # Nothing is saved by looking.
    assert platform.results.view(ME, campaign).imports == ()


def test_the_days_and_names_are_what_google_is_asked_for(
    google: FakeGoogle, sources: ResultSources, campaign: str
) -> None:
    _look(sources, campaign)
    (question,) = google.questions
    assert question["dateRanges"] == [{"startDate": "2026-12-01", "endDate": "2026-12-20"}]
    name, pattern = (
        part["filter"]["stringFilter"]["value"]
        for part in question["dimensionFilter"]["orGroup"]["expressions"]
    )
    assert name == "summer-sale"
    assert pattern.isascii()
    assert "\\d" not in pattern


@pytest.mark.parametrize(
    ("typed", "asked"),
    [
        ("Winter Sale 2025!", "winter-sale-2025"),
        # Google writes this where a link has no name, and where it put rare ones together.
        ("(not set)", "not-set"),
        ("(other)", "other"),
    ],
)
def test_a_name_is_asked_for_as_this_program_writes_it_in_links(
    google: FakeGoogle, sources: ResultSources, campaign: str, typed: str, asked: str
) -> None:
    google.visits.append(("2026-12-03", typed, "ads-1-v1", 300, 0))
    seen = _look(sources, campaign, Asked(*DECEMBER.days, (typed, "Winter sale")))
    assert seen.found.asked.link_names == (asked, "winter-sale")
    assert f'"{asked}"' in json.dumps(google.questions)
    assert typed not in json.dumps(google.questions)
    assert seen.total is not None
    assert seen.total.visits == 70


def test_a_name_without_a_letter_or_a_digit_is_not_asked_for(
    google: FakeGoogle, sources: ResultSources, campaign: str
) -> None:
    with pytest.raises(ConfigurationError, match="a letter or a digit"):
        _look(sources, campaign, Asked(*DECEMBER.days, ("winter-sale", "???")))
    assert google.hosts == set()


def test_a_campaign_with_another_name_in_its_links(
    platform: Platform, sources: ResultSources, campaign: str
) -> None:
    _save(sources, campaign, Asked(date(2026, 12, 1), date(2026, 12, 3), ("winter-sale",)))
    view = platform.results.view(ME, campaign)
    assert [(c.name, c.visits) for c in view.channels] == [("Facebook", 70)]
    # The next question asks for the name of the campaign and for the one of last time.
    seen = _look(sources, campaign)
    assert seen.found.asked.link_names == ("summer-sale", "winter-sale")
    assert seen.total is not None
    assert seen.total.visits == 57 + 70
    # The rows of the winter sale without a text of this campaign are told as well.
    assert seen.found.left_out[0].visits == 513


def test_campaigns_with_the_same_name_in_their_links_are_named(
    platform: Platform, sources: ResultSources, campaign: str
) -> None:
    campaign_data.campaign(platform, name="Summer SALE!")
    campaign_data.campaign(platform, name="Winter sale")
    campaign_data.campaign(platform, name="summer sale", scope=OTHER)
    assert _look(sources, campaign).namesakes == ("Summer SALE!",)


def test_a_campaign_that_had_the_name_when_its_links_went_out_is_named(
    platform: Platform, sources: ResultSources, campaign: str
) -> None:
    def renamed(scope: Scope, campaign_id: str, name: str) -> None:
        sources.save(
            scope,
            campaign_id,
            "ga4",
            DECEMBER,
            _look(sources, campaign_id, scope=scope).fingerprint,
        )
        platform.campaigns.update(scope, campaign_id, revision=1, name=name)

    renamed(ME, campaign, "Autumn sale")
    # What another tenant asked for is nobody's business.
    renamed(OTHER, campaign_data.campaign(platform, scope=OTHER), "Autumn offers")
    new = campaign_data.campaign(platform, name="Summer sale")
    assert _look(sources, new).namesakes == ("Autumn sale",)
    # The one with the visits looks for its earlier name itself, and hears of the new one.
    assert _look(sources, campaign).namesakes == ("Summer sale",)


@pytest.mark.parametrize(
    ("first", "last", "words"),
    [
        (date(2026, 12, 2), date(2026, 12, 1), "after the last"),
        (date(2024, 12, 1), date(2026, 12, 2), "two years"),
        (date(2026, 12, 1), date(2027, 1, 1), "future"),
    ],
)
def test_days_that_cannot_be_asked_for(
    google: FakeGoogle, sources: ResultSources, campaign: str, first: date, last: date, words: str
) -> None:
    with pytest.raises(ConfigurationError, match=words):
        _look(sources, campaign, Asked(first, last))
    assert google.hosts == set()


def test_two_years_and_today_can_be_asked_for(sources: ResultSources, campaign: str) -> None:
    seen = _look(sources, campaign, Asked(date(2024, 12, 31), date(2026, 12, 31)))
    assert seen.found.limits == (Limit(kind="unfinished", day=date(2026, 12, 28)),)


# --------------------------------------------------------------------------- #
# Save
# --------------------------------------------------------------------------- #
def test_what_is_saved_is_what_was_shown(
    platform: Platform, google: FakeGoogle, sources: ResultSources, campaign: str
) -> None:
    seen = _look(sources, campaign)
    google.visits.append(("2026-12-04", "summer-sale", "ads-1-v1", 1, 0))  # meanwhile
    saved = sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert len(google.questions) == 1  # Google is not asked a second time
    assert (saved.source, saved.name, saved.rows) == ("ga4", "Google Analytics", 3)
    assert (saved.first_day, saved.last_day) == DECEMBER.days
    assert saved.link_names == ("summer-sale",)
    view = platform.results.view(ME, campaign)
    assert view.total is not None
    assert (view.total.visits, view.total.key_events) == (57, 6.5)
    # The same answer again adds nothing.
    google.visits.pop()
    again = _look(sources, campaign)
    assert again.same is not None
    assert again.same.id == saved.id
    with pytest.raises(ConflictError, match="here already"):
        sources.save(ME, campaign, "ga4", DECEMBER, again.fingerprint)


def test_a_day_that_is_asked_for_again_is_replaced(
    platform: Platform, google: FakeGoogle, sources: ResultSources, campaign: str
) -> None:
    _save(sources, campaign)
    google.visits[0] = ("2026-12-02", "summer-sale", "ads-1-v1", 50, 3)
    later = Asked(date(2026, 12, 2), date(2026, 12, 2))
    assert _look(sources, campaign, later).replaced == 2
    _save(sources, campaign, later)
    view = platform.results.view(ME, campaign)
    assert view.total is not None
    assert view.total.visits == 50 + 2 + 10 + 5
    assert [(i.rows, i.counted) for i in view.imports] == [(2, 2), (3, 1)]


@pytest.mark.parametrize("before", [40, 0])
def test_an_answer_that_counts_no_more_can_be_saved_again(
    platform: Platform, google: FakeGoogle, sources: ResultSources, campaign: str, before: int
) -> None:
    """The second of December changes and changes back. With no visit at first, the first import
    still counts with all its rows afterwards, and the page has other numbers all the same."""

    def visits(second: int) -> int:
        google.visits[:] = [
            ("2026-12-02", "summer-sale", "ads-1-v1", second, 0),
            ("2026-12-03", "summer-sale", "ads-1-v1", 10, 0),
        ][second == 0 :]
        return second + 10

    def on_the_page() -> int | None:
        total = platform.results.view(ME, campaign).total
        return total and total.visits

    all_days = visits(before)
    _save(sources, campaign)
    assert on_the_page() == all_days
    visits(5)
    _save(sources, campaign, Asked(date(2026, 12, 2), date(2026, 12, 2)))
    assert on_the_page() == 15
    visits(before)
    seen = _look(sources, campaign)
    assert seen.total is not None
    assert (seen.total.visits, seen.same) == (all_days, None)
    sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert on_the_page() == all_days
    assert len(platform.results.view(ME, campaign).imports) == 1


def test_an_answer_that_is_final_by_now_takes_the_place_of_the_early_one(
    platform: Platform, clock: Clock, sources: ResultSources, campaign: str
) -> None:
    asked = Asked(date(2026, 12, 1), date(2026, 12, 29))
    _save(sources, campaign, asked)
    early = platform.results.view(ME, campaign)
    assert [limit.kind for group in early.limits for limit in group.limits] == ["unfinished"]
    clock.now += 5 * 24 * 60 * 60
    # The same visits, and now it is sure that these are all.
    seen = _look(sources, campaign, asked)
    assert seen.same is None
    sources.save(ME, campaign, "ga4", asked, seen.fingerprint)
    view = platform.results.view(ME, campaign)
    assert (view.limits, len(view.imports)) == ((), 1)
    assert view.total == early.total
    assert _look(sources, campaign, asked).same is not None


def test_a_name_that_brings_no_visit_is_kept_for_the_next_time(
    sources: ResultSources, campaign: str
) -> None:
    _save(sources, campaign)
    _save(sources, campaign, Asked(*DECEMBER.days, ("summer-sale", "spring-sale")))
    names = _look(sources, campaign).found.asked.link_names
    assert names == ("summer-sale", "spring-sale")


def test_an_answer_that_is_not_held_any_more_is_asked_for_again(
    google: FakeGoogle, clock: Clock, sources: ResultSources, campaign: str
) -> None:
    seen = _look(sources, campaign)
    clock.now += 16 * 60
    google.visits.append(("2026-12-04", "summer-sale", "ads-1-v1", 1, 0))
    with pytest.raises(ConflictError, match="other numbers now than the ones you saw"):
        sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    google.visits.pop()
    sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert len(google.questions) == 3


def test_an_accepted_answer_belongs_to_its_days(sources: ResultSources, campaign: str) -> None:
    seen = _look(sources, campaign)
    with pytest.raises(ConflictError, match="other numbers"):
        other = Asked(date(2026, 12, 1), date(2026, 12, 19))
        sources.save(ME, campaign, "ga4", other, seen.fingerprint)


def test_only_a_few_answers_are_held(
    google: FakeGoogle, sources: ResultSources, campaign: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sources_module, "_HELD", 1)
    seen = _look(sources, campaign)
    _look(sources, campaign, Asked(date(2026, 12, 2), date(2026, 12, 3)))
    sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert len(google.questions) == 3


def test_no_visit_is_nothing_to_save(
    platform: Platform, google: FakeGoogle, sources: ResultSources, campaign: str
) -> None:
    google.visits.clear()
    seen = _look(sources, campaign)
    assert (seen.found.rows, seen.found.left_out, seen.total, seen.same) == ((), (), None, None)
    with pytest.raises(ConfigurationError, match="nothing was saved"):
        sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert platform.results.view(ME, campaign).imports == ()


# --------------------------------------------------------------------------- #
# How often
# --------------------------------------------------------------------------- #
def test_one_tenant_cannot_use_up_the_quota_of_all(
    platform: Platform, google: FakeGoogle, clock: Clock, sources: ResultSources, campaign: str
) -> None:
    _count(sources, clock, tenant=2, server=3)
    seen = _look(sources, campaign)
    clock.now += 10 * 60
    # Google is not asked again for an answer that is held.
    sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    _look(sources, campaign)
    with pytest.raises(TooManyQuestionsError) as refused:
        _look(sources, campaign)
    assert str(refused.value) == (
        "Google Analytics got 2 requests from you within an hour, which is the limit. "
        "Ask again in 50 minutes."
    )
    assert refused.value.retry_after == 50 * 60
    assert len(google.questions) == 2
    # Somebody else can still ask, until it is enough for the whole server.
    theirs = campaign_data.campaign(platform, scope=OTHER)
    clock.now += 60
    _look(sources, theirs, scope=OTHER)
    with pytest.raises(TooManyQuestionsError) as refused:
        _look(sources, theirs, scope=OTHER)
    assert str(refused.value) == (
        "Google Analytics got 3 requests from this server within an hour, which is the limit "
        "for all who use it. Ask again in 49 minutes."
    )
    assert len(google.questions) == 3
    clock.now += 49 * 60
    _look(sources, campaign)
    assert len(google.questions) == 4


def test_an_answer_that_is_asked_for_again_to_save_it_counts(
    platform: Platform, google: FakeGoogle, clock: Clock, sources: ResultSources, campaign: str
) -> None:
    _count(sources, clock, tenant=1, server=9)
    seen = _look(sources, campaign)
    clock.now += 16 * 60
    with pytest.raises(TooManyQuestionsError, match="Ask again in 44 minutes"):
        sources.save(ME, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert (len(google.questions), platform.results.view(ME, campaign).imports) == (1, ())


def test_only_what_the_service_is_asked_counts(
    google: FakeGoogle, clock: Clock, sources: ResultSources, campaign: str
) -> None:
    _count(sources, clock, tenant=1, server=1)
    for asked in (Asked(*DECEMBER.days[::-1]), Asked(*DECEMBER.days, ("???",))):
        with pytest.raises(ConfigurationError):
            _look(sources, campaign, asked)
    source = sources._sources["ga4"]
    client, source._client, source._problem = source._client, None, "No key."
    with pytest.raises(ConfigurationError, match="No key"):
        _look(sources, campaign)
    source._client = client
    _look(sources, campaign)
    assert len(google.questions) == 1


# --------------------------------------------------------------------------- #
# Tenants and settings
# --------------------------------------------------------------------------- #
def test_another_tenant_reaches_no_campaign_and_hears_of_no_other_name(
    platform: Platform, google: FakeGoogle, sources: ResultSources, campaign: str
) -> None:
    seen = _look(sources, campaign)
    google.questions.clear()
    with pytest.raises(NotFoundError, match="Campaign"):
        _look(sources, campaign, scope=OTHER)
    with pytest.raises(NotFoundError, match="Campaign"):
        sources.save(OTHER, campaign, "ga4", DECEMBER, seen.fingerprint)
    assert google.questions == []
    # With a campaign of their own they read only its links, not that there is a winter sale.
    theirs = campaign_data.campaign(platform, scope=OTHER)
    found = _look(sources, theirs, scope=OTHER).found
    assert [group.reason for group in found.left_out] == ["unknown_text", "no_text"]
    (question,) = google.questions
    assert len(question["dimensionFilter"]["orGroup"]["expressions"]) == 1
    # An answer that is held for one person is not there for another.
    assert platform.results.view(OTHER, theirs).imports == ()


def test_a_service_that_is_not_set_up_is_not_there(tmp_path: Path) -> None:
    platform = campaign_data.platform(tmp_path)
    try:
        assert platform.result_sources.states() == ()
        with pytest.raises(NotFoundError, match="is set up"):
            _look(platform.result_sources, campaign_data.campaign(platform))
    finally:
        platform.close()


@pytest.mark.parametrize(
    ("values", "problem"),
    [
        ({"ga4_property_id": "G-ABC"}, "CF_GA4_PROPERTY_ID must be the number"),
        ({"ga4_property_id": "123"}, "CF_GA4_KEY_FILE is missing"),
        ({"ga4_key_file": "key.json"}, "CF_GA4_PROPERTY_ID must be the number"),
        ({"ga4_property_id": "123", "ga4_key_file": "nowhere.json"}, "cannot be read"),
    ],
)
def test_wrong_settings_are_a_message_and_no_crash(
    tmp_path: Path, values: dict[str, Any], problem: str
) -> None:
    platform = campaign_data.platform(tmp_path, **values)
    try:
        (state,) = platform.result_sources.states()
        assert (state.id, state.name) == ("ga4", "Google Analytics")
        assert state.problem is not None
        assert problem in state.problem
        assert "nowhere" not in state.problem
        with pytest.raises(ConfigurationError, match=problem):
            _look(platform.result_sources, campaign_data.campaign(platform))
    finally:
        platform.close()


def test_the_settings_have_the_names_of_the_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CF_GA4_PROPERTY_ID", "123")
    monkeypatch.setenv("CF_GA4_KEY_FILE", "C:\\keys\\ga4.json")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (settings.ga4_property_id, settings.ga4_key_file) == ("123", "C:\\keys\\ga4.json")
