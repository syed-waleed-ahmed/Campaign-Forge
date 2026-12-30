"""Visits and key events beside what the channels report about themselves."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from campaign_forge.domain.performance import Limit, SiteRow
from campaign_forge.services import Platform, ResultsService
from campaign_forge.services.assistant_context import _results
from tests import campaign_data
from tests.campaign_data import ME

FILE = (
    "Day,Channel,Ad content,Impressions,Clicks,Conversions\n"
    "2026-12-01,Facebook,ads-1-v1,1000,50,5\n"
    "2026-12-02,Facebook,ads-1-v1,1000,40,4\n"
)


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = campaign_data.platform(tmp_path)
    yield built
    built.close()


@pytest.fixture
def results(platform: Platform) -> ResultsService:
    return platform.results


@pytest.fixture
def campaign(platform: Platform) -> str:
    return campaign_data.campaign(platform)


def _visits(
    results: ResultsService,
    campaign: str,
    *rows: tuple[int, str, str, int, float],
    days: tuple[int, int] = (1, 3),
    limits: tuple[Limit, ...] = (),
) -> str:
    return results._store.add_visits(
        ME,
        campaign,
        source="ga4",
        name="Google Analytics",
        rows=[
            SiteRow(
                day=date(2026, 12, day), channel=channel, tag=tag, visits=visits, key_events=key
            )
            for day, channel, tag, visits, key in rows
        ],
        days=(date(2026, 12, days[0]), date(2026, 12, days[1])),
        limits=limits,
    ).id


def test_visits_stand_beside_the_numbers_of_the_channels(
    results: ResultsService, campaign: str
) -> None:
    results.add(ME, campaign, FILE.encode(), name="ads.csv")
    _visits(
        results,
        campaign,
        (1, "facebook", "ads-1-v1", 40, 2),
        (2, "Google Search", "ads-2-v1", 10, 3.5),
    )
    view = results.view(ME, campaign)
    facebook, search = view.channels
    # One channel, whatever its name is written like, and no number of one kind in the other.
    assert (facebook.name, facebook.clicks, facebook.visits, facebook.key_events) == (
        "Facebook",
        90,
        40,
        2,
    )
    assert facebook.key_events_per_visit == 0.05
    assert (search.name, search.clicks, search.visits) == ("Google Search", None, 10)
    assert view.reporting == 1
    # Google Search reports nothing about itself, which is no gap in the clicks.
    assert view.total is not None
    assert (view.total.clicks, view.total.conversions, view.total.spend) == (90, 9, None)
    assert (view.total.visits, view.total.key_events) == (50, 5.5)
    assert view.total.key_events_per_visit == 0.11
    assert [(t.tag, t.metrics.clicks, t.metrics.visits) for t in view.texts] == [
        ("ads-1-v1", 90, 40),
        ("ads-2-v1", None, 10),
    ]


def test_visits_alone_are_results_too(results: ResultsService, campaign: str) -> None:
    _visits(results, campaign, (1, "Email", "email-1-v1", 8, 0))
    view = results.view(ME, campaign)
    assert view.total is not None
    # Nobody told how many clicks there were, so it is not 0.
    assert (view.total.clicks, view.total.visits, view.total.key_events) == (None, 8, 0)
    assert view.reporting == 0


def test_a_day_without_a_visit_is_0_if_it_was_asked_for(
    results: ResultsService, campaign: str
) -> None:
    results.add(ME, campaign, (FILE + "2026-12-05,Facebook,,10,1,0\n").encode(), name="ads.csv")
    _visits(results, campaign, (2, "Facebook", "ads-1-v1", 7, 1))
    days = results.view(ME, campaign).days
    assert [
        (d.metrics.name[-2:], d.metrics.visits, d.metrics.clicks, d.channels) for d in days
    ] == [
        ("01", 0, 50, 1),
        ("02", 7, 40, 1),
        ("03", 0, None, 0),
        ("05", None, 1, 1),
    ]


@pytest.mark.parametrize(
    "limit",
    [
        Limit(kind="withheld"),
        Limit(kind="other_row"),
        Limit(kind="cut", day=date(2026, 12, 2)),
        Limit(kind="cut"),
        Limit(kind="unfinished", day=date(2026, 12, 1)),
        Limit(kind="unfinished"),
    ],
)
def test_a_day_is_not_0_if_something_may_be_held_back(
    results: ResultsService, campaign: str, limit: Limit
) -> None:
    _visits(results, campaign, (2, "Facebook", "ads-1-v1", 7, 1), days=(1, 2), limits=(limit,))
    assert [d.metrics.name for d in results.view(ME, campaign).days] == ["2026-12-02"]


@pytest.mark.parametrize(
    ("limit", "days"),
    [
        (Limit(kind="unfinished", day=date(2026, 12, 3)), {"01": 0, "02": 7}),
        (Limit(kind="cut", day=date(2026, 12, 2)), {"02": 7, "03": 0, "04": 0}),
        # The numbers of a sample are an estimate, also a 0.
        (Limit(kind="sampled", share=0.5), {"01": 0, "02": 7, "03": 0, "04": 0}),
    ],
)
def test_the_days_that_a_limit_is_not_about_are_known(
    results: ResultsService, campaign: str, limit: Limit, days: dict[str, int]
) -> None:
    _visits(results, campaign, (2, "Facebook", "ads-1-v1", 7, 1), days=(1, 4), limits=(limit,))
    shown = results.view(ME, campaign).days
    assert {day.metrics.name[-2:]: day.metrics.visits for day in shown} == days


def test_a_newer_answer_decides_what_silence_means(results: ResultsService, campaign: str) -> None:
    _visits(results, campaign, (1, "Facebook", "ads-1-v1", 7, 1), days=(1, 3))
    withheld = (Limit(kind="withheld"),)
    _visits(results, campaign, (4, "Facebook", "ads-1-v1", 9, 1), days=(3, 4), limits=withheld)
    days = {d.metrics.name[-2:]: d.metrics.visits for d in results.view(ME, campaign).days}
    assert days == {"01": 7, "02": 0, "04": 9}


def test_targets_and_tests_know_visits(results: ResultsService, campaign: str) -> None:
    results.set_target(ME, campaign, "visits", 40)
    results.set_target(ME, campaign, "key_events", 100)
    results.set_target(ME, campaign, "clicks", 5)
    results.set_target(ME, campaign, "key_events_per_visit", 1.5)  # it can be more than one
    _visits(results, campaign, (1, "Facebook", "ads-1-v1", 50, 5))
    view = results.view(ME, campaign)
    assert [(t.metric, t.measured, t.state, t.missing) for t in view.targets] == [
        ("clicks", None, "no_data", ()),
        ("visits", 50, "met", ()),
        ("key_events", 5, "not_met", ()),
        ("key_events_per_visit", 0.1, "not_met", ()),
    ]
    (plan,) = view.tests
    assert (plan.name, plan.rate, plan.hits, plan.base) == ("Facebook", "key_event", 5, 50)


@pytest.mark.parametrize(
    "limit",
    [
        Limit(kind="withheld"),
        Limit(kind="other_row"),
        Limit(kind="cut", day=date(2026, 12, 2)),
        Limit(kind="unfinished", day=date(2026, 12, 3)),
    ],
)
def test_a_goal_is_not_missed_by_a_number_that_can_be_higher(
    results: ResultsService, campaign: str, limit: Limit
) -> None:
    results.set_target(ME, campaign, "visits", 40)
    results.set_target(ME, campaign, "key_events", 100)

    def goals() -> dict[str, tuple[str, float | None, float | None, tuple[str, ...]]]:
        view = results.view(ME, campaign)
        return {t.metric: (t.state, t.measured, t.known, t.missing) for t in view.targets}

    _visits(results, campaign, (2, "Facebook", "ads-1-v1", 50, 5), limits=(limit,))
    # What is reached stays reached.
    assert goals() == {"visits": ("met", None, 50, ()), "key_events": ("no_data", None, 5, ())}
    said = _results("How is it going?", results.view(ME, campaign))
    assert "- visits: target 40, at least 50 (there can be more), met" in said
    assert "- key events: target 100, at least 5 (there can be more), unknown whether" in said
    # A newer answer without such a limit is the whole number.
    _visits(results, campaign, (2, "Facebook", "ads-1-v1", 51, 6))
    assert goals() == {"visits": ("met", 51, None, ()), "key_events": ("not_met", 6, None, ())}


def test_a_sample_is_no_lower_limit(results: ResultsService, campaign: str) -> None:
    results.set_target(ME, campaign, "visits", 60)
    sampled = (Limit(kind="sampled", share=0.5),)
    _visits(results, campaign, (2, "Facebook", "ads-1-v1", 50, 5), limits=sampled)
    (goal,) = results.view(ME, campaign).targets
    assert (goal.state, goal.measured, goal.known) == ("not_met", 50, None)


def test_two_texts_are_compared_by_key_events(results: ResultsService, campaign: str) -> None:
    _visits(
        results,
        campaign,
        (1, "Facebook", "ads-1-v1", 5000, 250),
        (1, "Google Search", "ads-2-v1", 5000, 400),
        (1, "Email", "email-1-v1", 10, 12),
    )

    def compare(second: str) -> tuple[str, float | None]:
        found = results.compare(
            ME, campaign, first="ads-1-v1", second=second, rate="key_event", lift=0.5
        )
        return found.state, found.second.share

    assert compare("ads-2-v1") == ("second", 0.08)
    assert compare("email-1-v1") == ("no_data", 1.2)


def test_the_assistant_hears_where_visits_are_from(results: ResultsService, campaign: str) -> None:
    results.add(ME, campaign, FILE.encode(), name="ads.csv")
    before = _results("How is it going?", results.view(ME, campaign))
    assert "visits" not in before
    limits = (Limit(kind="unfinished", day=date(2026, 12, 2)), Limit(kind="withheld"))
    _visits(results, campaign, (1, "Facebook", "ads-1-v1", 40, 2), limits=limits)
    text = _results("How is it going?", results.view(ME, campaign))
    assert "Visits and key events are what Google Analytics counted on the website." in text
    assert "From 2026-12-02 on it was still counting, so they can be too low." in text
    assert "Small numbers were held back" in text
    assert "visits 40, key events 2, key events per visit 0.0500" in text


def test_limits_stand_until_a_newer_answer_is_about_their_days(
    results: ResultsService, campaign: str
) -> None:
    def limits() -> dict[str, tuple[float | None, date | None]]:
        groups = results.view(ME, campaign).limits
        assert [(g.source, g.name) for g in groups] in ([], [("ga4", "Google Analytics")])
        return {limit.kind: (limit.share, limit.day) for g in groups for limit in g.limits}

    row = (1, "Facebook", "ads-1-v1", 7, 1)
    unfinished = Limit(kind="unfinished", day=date(2026, 12, 9))
    cut = Limit(kind="cut", day=date(2026, 12, 3))
    _visits(
        results,
        campaign,
        row,
        days=(1, 10),
        limits=(unfinished, cut, Limit(kind="sampled", share=0.5)),
    )
    assert limits() == {
        "unfinished": (None, date(2026, 12, 9)),
        "cut": (None, date(2026, 12, 3)),
        "sampled": (0.5, None),
    }
    # The end is known by now. The start still counts, with a harder limit from before.
    later = Limit(kind="unfinished", day=date(2026, 12, 14))
    more = Limit(kind="sampled", share=0.8)
    _visits(results, campaign, (9, *row[1:]), days=(8, 15), limits=(later, more))
    assert limits() == {
        "unfinished": (None, date(2026, 12, 14)),
        "cut": (None, date(2026, 12, 3)),
        "sampled": (0.5, None),
    }
    _visits(results, campaign, (2, *row[1:]), days=(1, 20))
    assert limits() == {}
    # An unknown share says less than any other.
    _visits(results, campaign, row, days=(1, 21), limits=(Limit(kind="sampled"),))
    _visits(results, campaign, row, days=(1, 9), limits=(Limit(kind="sampled", share=0.5),))
    assert limits() == {"sampled": (None, None)}
