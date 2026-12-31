"""Totals of single posts and emails beside the numbers of files (ADR-075)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.domain.performance import (
    Limit,
    PerformanceImport,
    PerformanceRow,
    SiteRow,
    Source,
)
from campaign_forge.exceptions import CapacityError, ConflictError, NotFoundError
from campaign_forge.services import Platform, ResultsService
from campaign_forge.services.assistant_context import _results
from campaign_forge.storage import performance as performance_module
from campaign_forge.storage.performance import totals_digest
from tests import campaign_data
from tests.campaign_data import ME, OTHER

ADS = (
    "Day,Channel,Impressions,Clicks,Spend\n"
    "2026-12-03,LinkedIn,10000,100,50\n"
    "2026-12-04,LinkedIn,8000,80,40\n"
)
#: A day, the channel, the text, impressions and clicks.
Total = tuple[int, str, str, int | None, int | None]
POST: Total = (3, "LinkedIn", "social-1-v1", 500, 10)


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


def _rows(*totals: Total) -> list[PerformanceRow]:
    return [
        PerformanceRow(
            day=date(2026, 12, day), channel=channel, tag=tag, impressions=shown, clicks=clicks
        )
        for day, channel, tag, shown, clicks in totals
    ]


def _save(
    results: ResultsService, campaign: str, *totals: Total, source: Source = "buffer"
) -> PerformanceImport:
    name = source.capitalize()
    return results._store.add_totals(ME, campaign, source=source, name=name, rows=_rows(*totals))


def _file(results: ResultsService, campaign: str, text: str, name: str = "ads.csv") -> None:
    results.add(ME, campaign, text.encode(), name=name)


def _shown(results: ResultsService, campaign: str) -> dict[str, tuple[int | None, int | None]]:
    channels = results.view(ME, campaign).channels
    return {channel.name: (channel.impressions, channel.clicks) for channel in channels}


# --------------------------------------------------------------------------- #
# What counts
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("file_first", [True, False])
def test_a_file_and_a_service_never_replace_each_other(
    results: ResultsService, campaign: str, file_first: bool
) -> None:
    """The ads of a day are in the file, and Buffer has a post of that day. No order of the two
    may take the numbers of one of them away."""
    for file in (True, False) if file_first else (False, True):
        if file:
            seen = results.preview(ME, campaign, ADS.encode())
            assert (seen.replaced, seen.same) == (0, None)
            _file(results, campaign, ADS)
        else:
            _save(results, campaign, POST)
    view = results.view(ME, campaign)
    (channel,) = view.channels
    assert (channel.impressions, channel.clicks) == (18_500, 190)
    # Buffer has no spend, so the spend of the channel is not all of it.
    assert channel.spend is None
    assert [(entry.rows, entry.counted) for entry in view.imports] in (
        [(1, 1), (2, 2)],
        [(2, 2), (1, 1)],
    )


@pytest.mark.parametrize("day", [3, 4])
def test_a_newer_total_takes_the_place_of_the_older_one(
    results: ResultsService, campaign: str, day: int
) -> None:
    """Whatever day the service names now: it is the same post, and it counts once."""
    _save(results, campaign, POST)
    _save(results, campaign, (day, "LinkedIn", "social-1-v1", 700, 12))
    assert _shown(results, campaign) == {"LinkedIn": (700, 12)}
    # Nothing of the older answer counts any more, and it can always be asked for again.
    assert [entry.counted for entry in results.view(ME, campaign).imports] == [1]


def test_a_post_that_a_newer_answer_does_not_have_keeps_its_last_number(
    results: ResultsService, campaign: str
) -> None:
    _save(results, campaign, POST, (5, "LinkedIn", "social-2-v1", 300, 6))
    # Another post went out on the day of the one that is gone, in the same channel.
    _save(
        results,
        campaign,
        (3, "LinkedIn", "social-1-v1", 600, 12),
        (5, "LinkedIn", "social-3-v1", 40, 1),
    )
    assert _shown(results, campaign) == {"LinkedIn": (940, 19)}
    imports = results.view(ME, campaign).imports
    assert [(entry.rows, entry.counted) for entry in imports] == [(2, 2), (2, 1)]
    # Without the newer answer, the older one counts with all it has.
    results.delete(ME, campaign, imports[0].id)
    assert _shown(results, campaign) == {"LinkedIn": (800, 16)}


def test_one_text_in_two_channels_is_two_posts(results: ResultsService, campaign: str) -> None:
    _save(results, campaign, POST, (3, "X", "social-1-v1", 70, 1))
    _save(results, campaign, (3, "LinkedIn", "social-1-v1", 600, 12))
    assert _shown(results, campaign) == {"LinkedIn": (600, 12), "X": (70, 1)}
    (text,) = results.view(ME, campaign).texts
    assert (text.tag, text.metrics.impressions, text.metrics.clicks) == ("social-1-v1", 670, 13)


def test_two_posts_of_one_text_in_one_channel_are_replaced_together(
    results: ResultsService, campaign: str
) -> None:
    """Nothing in a row says which of the two pages of a company it is from."""
    _save(results, campaign, POST, (4, "LinkedIn", "social-1-v1", 200, 2))
    assert _shown(results, campaign) == {"LinkedIn": (700, 12)}
    _save(results, campaign, (3, "LinkedIn", "social-1-v1", 510, 10))
    assert _shown(results, campaign) == {"LinkedIn": (510, 10)}


def test_two_services_do_not_replace_each_other(results: ResultsService, campaign: str) -> None:
    _save(results, campaign, POST)
    _save(results, campaign, (3, "Email", "email-1-v1", None, 40), source="brevo")
    view = results.view(ME, campaign)
    assert [(c.name, c.impressions, c.clicks) for c in view.channels] == [
        ("Email", None, 40),
        ("LinkedIn", 500, 10),
    ]
    assert view.total is not None
    assert (view.total.impressions, view.total.clicks) == (None, 50)


def test_the_same_totals_are_saved_once(results: ResultsService, campaign: str) -> None:
    store = results._store
    first = _save(results, campaign, POST)
    assert first.rows == first.counted == 1
    assert (first.source, first.name, first.limits, first.link_names) == (
        "buffer",
        "Buffer",
        (),
        (),
    )
    assert first.first_day == first.last_day == date(2026, 12, 3)
    digest = totals_digest("buffer", _rows(POST))
    assert store.same_totals(ME, campaign, digest) == first
    with pytest.raises(ConflictError, match="here already: Buffer"):
        _save(results, campaign, POST)
    # A second look that found more, and then the first one again.
    _save(results, campaign, (3, "LinkedIn", "social-1-v1", 501, 10))
    assert store.same_totals(ME, campaign, digest) is None
    _save(results, campaign, POST)
    assert _shown(results, campaign) == {"LinkedIn": (500, 10)}
    # A file with these numbers is another thing, and so is another service.
    text = "Day,Channel,Ad content,Impressions,Clicks\n2026-12-03,LinkedIn,social-1-v1,500,10\n"
    assert results.preview(ME, campaign, text.encode()).same is None
    assert store.same_totals(ME, campaign, totals_digest("brevo", _rows(POST))) is None
    _file(results, campaign, text)
    assert _shown(results, campaign) == {"LinkedIn": (1000, 20)}


def test_a_newer_answer_needs_no_room_beside_the_one_it_replaces(
    results: ResultsService, campaign: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(performance_module, "MAX_IMPORTS_PER_CAMPAIGN", 2)
    _file(results, campaign, ADS)
    _save(results, campaign, POST)
    _save(results, campaign, (3, "LinkedIn", "social-1-v1", 501, 10))
    with pytest.raises(CapacityError, match="already has 2 imports"):  # the first post counts still
        _save(results, campaign, (3, "LinkedIn", "social-2-v1", 40, 1))
    assert _shown(results, campaign) == {"LinkedIn": (18_501, 190)}


@pytest.mark.parametrize("person", [None, "Eve"])
def test_another_tenant_sees_and_saves_nothing(
    results: ResultsService, campaign: str, person: str | None
) -> None:
    """Neither with a key nor as a member of another team."""
    other = OTHER.model_copy(update={"person": person})
    store = results._store
    _save(results, campaign, POST)
    for call in (
        lambda: store.add_totals(other, campaign, source="buffer", name="B", rows=_rows(POST)),
        lambda: store.same_totals(other, campaign, totals_digest("buffer", _rows(POST))),
        lambda: store.service_rows(other, campaign),
        lambda: store.file_sums(other, campaign),
    ):
        with pytest.raises(NotFoundError, match="Campaign"):
            call()
    assert _shown(results, campaign) == {"LinkedIn": (500, 10)}


# --------------------------------------------------------------------------- #
# Totals are not visits
# --------------------------------------------------------------------------- #
def test_a_day_with_a_post_says_nothing_about_visits(
    results: ResultsService, campaign: str
) -> None:
    """Only a service that counts visits was asked for whole days, so only its silence is a 0."""
    _save(results, campaign, POST, (6, "LinkedIn", "social-2-v1", 10, 1))
    days = results.view(ME, campaign).days
    assert [(d.metrics.name[-2:], d.metrics.visits, d.metrics.clicks) for d in days] == [
        ("03", None, 10),
        ("06", None, 1),
    ]
    results._store.add_visits(
        ME,
        campaign,
        source="ga4",
        name="Google Analytics",
        rows=[SiteRow(day=date(2026, 12, 2), channel="X", tag="ads-1-v1", visits=7, key_events=0)],
        days=(date(2026, 12, 2), date(2026, 12, 3)),
        limits=(Limit(kind="sampled", share=0.5),),
    )
    # A newer answer about a post does not end what Google said of its days.
    _save(results, campaign, (3, "LinkedIn", "social-1-v1", 501, 10))
    view = results.view(ME, campaign)
    assert {d.metrics.name[-2:]: d.metrics.visits for d in view.days} == {
        "02": 7,
        "03": 0,
        "06": None,
    }
    assert [group.source for group in view.limits] == ["ga4"]
    assert results._store.link_names(ME) == {campaign: set()}


def test_the_assistant_hears_what_the_totals_are(results: ResultsService, campaign: str) -> None:
    _save(results, campaign, POST)
    said = _results("How is it going?", results.view(ME, campaign))
    assert "Visits and key events" not in said and "visits" not in said
    assert (
        "The numbers from Buffer are the totals of single posts since each one went out, as they "
        "were when somebody asked for them. A total stands on the day its post went out."
    ) in said
    _save(results, campaign, (3, "Email", "email-1-v1", None, 40), source="brevo")
    said = _results("How is it going?", results.view(ME, campaign))
    assert "The numbers from Buffer and Brevo are the totals of single posts and emails" in said


# --------------------------------------------------------------------------- #
# A file and a service with the same channel or the same text
# --------------------------------------------------------------------------- #
def _twice(results: ResultsService, campaign: str) -> list[tuple[str, str, str, tuple[str, ...]]]:
    found = results.view(ME, campaign).overlaps
    return [(o.service, o.channel, o.in_file, o.tags) for o in found]


def test_a_channel_with_a_file_and_a_service_is_named(
    results: ResultsService, campaign: str
) -> None:
    _save(results, campaign, POST)
    assert _twice(results, campaign) == []
    found = results.preview(ME, campaign, ADS.replace("LinkedIn", "linkedin").encode()).overlaps
    assert [(o.source, o.service, o.channel, o.in_file, o.tags) for o in found] == [
        ("buffer", "Buffer", "LinkedIn", "linkedin", ())
    ]
    _file(results, campaign, ADS)
    assert _twice(results, campaign) == [("Buffer", "LinkedIn", "LinkedIn", ())]
    said = _results("How is it going?", results.view(ME, campaign))
    assert (
        "Perhaps counted twice: LinkedIn has numbers from a file and from Buffer. If both are "
        "about the same posts, their impressions and clicks are in the totals twice."
    ) in said
    # It stands as long as both count.
    file = results.view(ME, campaign).imports[0]
    results.delete(ME, campaign, file.id)
    assert _twice(results, campaign) == []


def test_a_text_with_a_file_and_a_service_is_named_whatever_the_channel_is_called(
    results: ResultsService, campaign: str
) -> None:
    """The file calls the channel another name, so the same post stands there twice in silence."""
    text = (
        "Day,Channel,Ad content,Impressions,Clicks\n"
        "2026-12-03,LinkedIn Page,Social-1-V1,300,6\n"
        "2026-12-04,LinkedIn Page,social-1-v1,200,4\n"
        "2026-12-04,LinkedIn Page,social-2-v1,90,1\n"
    )
    _save(results, campaign, POST)
    _file(results, campaign, text)
    assert _twice(results, campaign) == [
        ("Buffer", "LinkedIn", "LinkedIn Page", ("social-1-v1",)),
    ]
    said = _results("How is it going?", results.view(ME, campaign))
    assert "LinkedIn Page in a file and LinkedIn from Buffer both name social-1-v1." in said


@pytest.mark.parametrize(
    "text",
    [
        # Money for the channel, and nothing that Buffer counts too.
        "Day,Channel,Spend\n2026-12-03,LinkedIn,50\n",
        # A 0 adds nothing to a total.
        "Day,Channel,Impressions,Clicks\n2026-12-03,LinkedIn,0,0\n",
        # Other channels, and rows that name no text.
        "Day,Channel,Impressions,Clicks\n2026-12-03,Google Ads,900,40\n",
        "Day,Channel,Ad content,Impressions,Clicks\n2026-12-03,Google Ads,ads-1-v1,900,40\n",
    ],
)
def test_numbers_that_cannot_be_the_same_get_no_notice(
    results: ResultsService, campaign: str, text: str
) -> None:
    _save(results, campaign, POST)
    assert results.preview(ME, campaign, text.encode()).overlaps == ()
    _file(results, campaign, text)
    assert _twice(results, campaign) == []


def test_the_notice_is_about_numbers_that_both_have(results: ResultsService, campaign: str) -> None:
    _save(results, campaign, (3, "Email", "email-1-v1", None, 40), source="brevo")
    shown: Any = "Day,Channel,Impressions\n2026-12-03,Email,900\n"
    _file(results, campaign, shown)  # Brevo gives no impressions
    assert _twice(results, campaign) == []
    _file(results, campaign, "Day,Channel,Clicks\n2026-12-04,Email,9\n", name="clicks.csv")
    assert _twice(results, campaign) == [("Brevo", "Email", "Email", ())]


# --------------------------------------------------------------------------- #
# Goals
# --------------------------------------------------------------------------- #
def test_a_goal_can_be_reached_by_what_is_known_and_not_missed(
    results: ResultsService, campaign: str
) -> None:
    results.set_target(ME, campaign, "impressions", 400)
    results.set_target(ME, campaign, "clicks", 60)
    # Buffer said nothing about the clicks of the second post.
    _save(results, campaign, POST, (5, "LinkedIn", "social-2-v1", 300, None))
    goals = {t.metric: (t.state, t.measured, t.known) for t in results.view(ME, campaign).targets}
    assert goals == {"impressions": ("met", 800, None), "clicks": ("no_data", None, 10)}
