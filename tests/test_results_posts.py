"""The numbers of posts in Buffer and emails in Brevo, for the results of a campaign (ADR-075).

Everything here is asked of a stand-in. No published post and no sent email was read yet.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.domain import Scope
from campaign_forge.domain.delivery import Destination
from campaign_forge.domain.performance import Source
from campaign_forge.exceptions import (
    ConfigurationError,
    ConflictError,
    NotFoundError,
    ResultSourceError,
    TooManyQuestionsError,
)
from campaign_forge.services import results_buffer
from campaign_forge.services.connectors import Clients
from campaign_forge.services.results import Results
from campaign_forge.services.results_overlaps import Overlap
from campaign_forge.services.results_posts import TotalsPreview, sent_sources
from campaign_forge.services.results_sources import Asked, Questions, Quota, ResultSources
from tests import campaign_data
from tests.campaign_data import ME, OTHER
from tests.fake_services import FakeServices, Trouble, fake_services, refused
from tests.test_connectors import DELIVERED, UNKNOWN, World

BUFFER, BREVO = Destination.BUFFER, Destination.BREVO
#: What a post had when it was counted.
SEEN = {"impressions": 500, "clicks": 10}
LINKEDIN = "Day,Channel,Impressions,Clicks,Spend\n2026-12-03,LinkedIn,10000,100,50\n"


def _day(number: int) -> str:
    """An hour on a day in December, as both services write it."""
    return f"2026-12-{number:02}T09:00:00.000Z"


def _calendar() -> Any:
    """As many posts as a calendar can have, all of them for LinkedIn."""
    post = {"platform": "LinkedIn", "format": "post", "hashtags": [], "visual_idea": "The bottle"}
    captions = [f"Cold water, day {day}." for day in range(1, 21)]
    posts = [{**post, "day": day, "caption": words} for day, words in enumerate(captions, 1)]
    return {"weeks": 4, "posts": posts}


class Clock:
    """The time of the limits. It passes when a test says so, or when the app waits."""

    def __init__(self) -> None:
        self.now = 1_000_000.0
        self.pauses: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.now += seconds


class Page:
    """The page Results of a person with a campaign, with Buffer and Brevo to ask."""

    def __init__(self, world: World, clients: Clients | None = None) -> None:
        self.world, self.fake, self.clock = world, world.fake, Clock()
        platform = world.platform
        parts = (world.store, platform.results._store, platform._campaign_store, platform.results)
        sources = sent_sources(
            clients or self.fake.clients(),
            world.service.channels,
            *parts,
            clock=self.clock,
            sleep=self.clock.sleep,
        )
        self.sources = ResultSources(sources, platform._campaign_store, clock=self.clock)
        for source in sources:
            self.count(source.id, source.quota)
        self._last: dict[tuple[int, str], str] = {}

    def count(self, source: Source, quota: Quota) -> None:
        """Count the requests from now on, with these limits."""
        self.sources._questions[source] = Questions(source.capitalize(), quota, clock=self.clock)

    def sends(self, *places: tuple[int, str]) -> list[str]:
        """Send posts to channels, one after the other. Their ids in Buffer."""
        for part, channel in places:
            self.world.now += timedelta(seconds=1)
            delivery = self.world.post(channel, part, after=self._last.get((part, channel)))
            assert self.world.sent().status is DELIVERED
            self._last[part, channel] = delivery.id
        return [post["id"] for post in self.fake.posts[-len(places) :]]

    def mails(self, *parts: int) -> list[int]:
        """Send emails. Their ids in Brevo."""
        for part in parts:
            self.world.now += timedelta(seconds=1)
            self.world.mail(part)
            assert self.world.sent().status is DELIVERED
        return [email["id"] for email in self.fake.emails[-len(parts) :]]

    def delete(self, *posts: str) -> None:
        """Somebody deletes posts in Buffer."""
        self.fake.posts = [post for post in self.fake.posts if post["id"] not in posts]

    def remove(self, channel: str) -> None:
        """Somebody removes an account from Buffer. The app has not looked for some minutes."""
        self.fake.channels = [c for c in self.fake.channels if c["id"] != channel]
        self.world.now += timedelta(minutes=5)

    def look(self, source: Source = "buffer", scope: Scope = ME) -> TotalsPreview:
        seen = self.sources.look(scope, self.world.campaign, source)
        assert isinstance(seen, TotalsPreview)
        return seen

    def save(self, source: Source = "buffer") -> str:
        fingerprint = self.look(source).fingerprint
        return self.sources.save(ME, self.world.campaign, source, None, fingerprint).id

    def file(self, text: str) -> None:
        self.world.platform.results.add(ME, self.world.campaign, text.encode(), name="ads.csv")

    def view(self) -> Results:
        return self.world.platform.results.view(ME, self.world.campaign)

    def asks(self) -> list[str]:
        """What the services were asked since the last time. Posts are given as their number."""
        asked = [f"{op.count('post')} posts" if op[0] == "p" else op for op in self.fake.asked]
        self.fake.asked.clear()
        return asked


Numbers = dict[str, tuple[int | None, int | None]]


def _numbers(seen: TotalsPreview) -> Numbers:
    return {row.tag: (row.impressions, row.clicks) for row in seen.found.rows}


def _why(seen: TotalsPreview) -> list[tuple[str, str]]:
    return [(part.tag, why.reason) for part, why in seen.found.left_out]


def _shown(page: Page) -> Numbers:
    return {channel.name: (channel.impressions, channel.clicks) for channel in page.view().channels}


@pytest.fixture
def fake() -> Iterator[FakeServices]:
    with fake_services() as services:
        yield services


@pytest.fixture
def world(tmp_path: Path, fake: FakeServices) -> Iterator[World]:
    built = World(tmp_path, fake, social=_calendar())
    yield built
    built.platform.close()


@pytest.fixture
def page(world: World) -> Page:
    return Page(world)


# --------------------------------------------------------------------------- #
# What was sent from here
# --------------------------------------------------------------------------- #
def test_every_post_that_was_made_is_known_and_every_one_that_may_be_there(
    world: World, fake: FakeServices
) -> None:
    first = world.post()
    world.sent()
    world.now += timedelta(minutes=1)
    world.post(after=first.id)  # a second one for the same channel, on purpose
    world.sent()
    world.now += timedelta(minutes=1)
    fake.trouble += [Trouble(503, "busy"), Trouble(400, {})]
    world.post("fb", 4)
    world.sent()  # nobody knows
    world.post("x", 3)
    world.sent()  # refused
    world.post("ig", 2)  # still waits
    made = world.store.made(ME, world.campaign, BUFFER)
    assert [(d.part, d.target, d.remote_id, d.status) for d in made] == [
        (4, "fb", None, UNKNOWN),
        (1, "li", "post-2", DELIVERED),
        (1, "li", "post-1", DELIVERED),
    ]
    assert world.store.made(ME, world.campaign, BREVO) == []
    with pytest.raises(NotFoundError, match="Campaign"):
        world.store.made(OTHER, world.campaign, BUFFER)


# --------------------------------------------------------------------------- #
# What has a number
# --------------------------------------------------------------------------- #
def test_a_post_has_its_total_on_the_day_it_went_out(page: Page, fake: FakeServices) -> None:
    first, second, elsewhere = page.sends((1, "li"), (2, "li"), (3, "x"))
    fake.post_is_out(first, "2026-12-03T23:30:00.000Z", reactions=4, **SEEN)
    # In Rome it is the fourth already. All days here are in UTC.
    fake.post_is_out(second, "2026-12-04T00:30:00.000+01:00", impressions=80, clicks=1)
    # The channel is where it went, also if the text was written for LinkedIn.
    fake.post_is_out(elsewhere, _day(5), impressions=40, clicks=2)
    seen = page.look()
    third = date(2026, 12, 3)
    assert [(r.day, r.channel, r.tag, r.impressions, r.clicks) for r in seen.found.rows] == [
        (date(2026, 12, 5), "X", "social-3-v1", 40, 2),
        (third, "LinkedIn", "social-2-v1", 80, 1),
        (third, "LinkedIn", "social-1-v1", 500, 10),
    ]
    assert (seen.found.left_out, seen.found.more, seen.same, seen.replaced) == ([], 0, None, 0)
    newest = seen.found.parts[0]
    assert (newest.account, newest.text.part.label) == ("ecosip on X", "Cold water, day 3.")
    assert page.view().imports == ()  # looking saves nothing
    page.save()
    view = page.view()
    assert _shown(page) == {"LinkedIn": (580, 11), "X": (40, 2)}
    assert [text.tag for text in view.texts] == ["social-1-v1", "social-2-v1", "social-3-v1"]
    assert [(i.source, i.name, i.rows, i.counted) for i in view.imports] == [
        ("buffer", "Buffer", 3, 3)
    ]


def test_an_email_has_clicks_and_no_impressions(page: Page, fake: FakeServices) -> None:
    """``delivered`` does not say that somebody saw it, and programs open emails too."""
    first, second, _ = page.mails(1, 2, 3)
    opened = {"delivered": 118, "viewed": 95, "uniqueViews": 90}
    fake.email_is_out(first, _day(3), sent=120, clickers=12, uniqueClicks=9, **opened)
    fake.email_is_out(second, _day(4), sent=80)  # nobody clicked
    seen = page.look("brevo")
    assert [(row.day.day, row.channel, row.tag) for row in seen.found.rows] == [
        (4, "Email", "email-2-v1"),
        (3, "Email", "email-1-v1"),
    ]
    assert _numbers(seen) == {"email-1-v1": (None, 12), "email-2-v1": (None, 0)}
    assert _why(seen) == [("email-3-v1", "not_out")]
    page.save("brevo")
    assert _shown(page) == {"Email": (None, 12)}


def test_what_has_no_number_is_named_with_the_reason(page: Page, fake: FakeServices) -> None:
    """None of them may look like a post that nobody saw."""
    _, planned, reminder, new, silent, gone, out = page.sends(*((n, "li") for n in range(1, 8)))
    posts = {post["id"]: post for post in fake.posts}
    posts[planned]["status"] = "scheduled"
    fake.post_is_out(reminder, _day(3), **SEEN)
    posts[reminder]["notificationStatus"] = "notified"
    fake.post_is_out(new, _day(3), counted=False)
    fake.post_is_out(silent, _day(3), reactions=4)
    fake.post_is_out(out, _day(3), **SEEN)
    page.delete(gone)
    fake.trouble.append(Trouble(503, "busy"))
    page.world.now += timedelta(seconds=1)
    page.world.post("fb", 8)
    assert page.world.sent().status is UNKNOWN
    seen = page.look()
    assert _numbers(seen) == {"social-7-v1": (500, 10)}
    assert [(p.tag, w.channel, w.reason, w.state) for p, w in seen.found.left_out] == [
        ("social-8-v1", "Facebook", "unknown", ""),
        ("social-6-v1", "LinkedIn", "gone", ""),
        ("social-5-v1", "LinkedIn", "no_numbers", ""),
        ("social-4-v1", "LinkedIn", "not_counted", ""),
        ("social-3-v1", "LinkedIn", "reminder", ""),
        ("social-2-v1", "LinkedIn", "not_out", "scheduled"),
        ("social-1-v1", "LinkedIn", "not_out", "draft"),
    ]


def test_an_email_without_a_number_is_named_too(page: Page, fake: FakeServices) -> None:
    gone, new, other = page.mails(1, 2, 3)
    fake.email_is_out(new, _day(3))  # sent to nobody, as far as Brevo says
    fake.email_is_out(other, _day(3), sent=70, clickers=5)
    fake.emails[0]["id"] = 99
    assert _why(page.look("brevo")) == [("email-2-v1", "not_counted"), ("email-1-v1", "gone")]
    # The ids of Brevo are small numbers. After a change of the account, the same one can be
    # another email, and that was not made when this one was sent.
    fake.emails[2]["createdAt"] = "2026-01-02T10:00:00.000Z"
    seen = page.look("brevo")
    assert (seen.found.rows, _why(seen)[0]) == ([], ("email-3-v1", "gone"))
    assert gone == 11


def test_without_its_date_nothing_has_a_number(page: Page, fake: FakeServices) -> None:
    """An email in the archive had one before: Brevo gives the date "only if 'status' of the
    campaign is 'sent'"."""
    (post,), (email,) = page.sends((1, "li")), page.mails(1)
    fake.post_is_out(post, _day(3), **SEEN)
    fake.email_is_out(email, _day(3), sent=70, clickers=5)
    page.save("buffer")
    page.save("brevo")
    fake.posts[0]["sentAt"] = None
    fake.emails[0] |= {"status": "archive", "sentDate": None}
    states: list[tuple[Source, str]] = [("buffer", "sent"), ("brevo", "archive")]
    for source, state in states:
        seen = page.look(source)
        ((part, why),) = seen.found.left_out
        assert (why.reason, why.state, seen.stays(part)) == ("no_date", state, True)


def test_the_words_of_a_service_are_shown_in_one_short_line(page: Page, fake: FakeServices) -> None:
    out, _ = page.sends((1, "li"), (2, "li"))
    fake.post_is_out(out, _day(3), **SEEN)
    fake.posts[0]["channelService"] = "new\nnetwork"
    fake.posts[1]["status"] = "lost " * 100
    seen = page.look()
    assert [row.channel for row in seen.found.rows] == ["new network"]
    ((_, why),) = seen.found.left_out
    assert why.state == "lost " * 60 + "..."


def test_a_0_that_buffer_gives_for_a_missing_number_is_none(page: Page, fake: FakeServices) -> None:
    """ "When the network leaves a value out of its report, the metric is still in the array with
    a value of 0." So it takes another post of the same account to know."""
    ids = page.sends((1, "li"), (2, "li"), (3, "li"), (4, "fb"), (5, "group"), (6, "group"))
    numbers = [(500, 0), (0, 3), (0, 0), (70, 2), (60, 0), (0, 0)]
    for post, (impressions, clicks) in zip(ids, numbers, strict=True):
        fake.post_is_out(post, _day(3), impressions=impressions, clicks=clicks, reactions=1)
    seen = page.look()
    assert _numbers(seen) == {
        "social-1-v1": (500, 0),  # this account has clicks elsewhere
        "social-2-v1": (None, 3),  # clicks without impressions: nobody reported those
        "social-4-v1": (70, 2),
        "social-5-v1": (60, None),  # another account of Facebook says nothing about this one
    }
    assert _why(seen) == [("social-6-v1", "no_numbers"), ("social-3-v1", "no_numbers")]


@pytest.mark.parametrize(
    "metric",
    [
        {"type": "impressions", "name": "", "value": 0.42, "unit": "percentage"},
        {"type": "impressions", "name": "", "value": 1.5, "unit": "count"},
        {"type": "impressions", "name": "", "value": -3, "unit": "count"},
        {"type": "impressions", "name": "", "value": 1e15, "unit": "count"},
        {"type": "views", "name": "", "value": 900, "unit": "count"},
        {"type": "reach", "name": "", "value": 900, "unit": "count"},
    ],
)
def test_only_a_count_with_the_meaning_of_the_page_is_taken(
    page: Page, fake: FakeServices, metric: Any
) -> None:
    (post,) = page.sends((1, "li"))
    fake.post_is_out(post, _day(3))
    fake.posts[0]["metrics"] = [metric]
    assert _why(page.look()) == [("social-1-v1", "no_numbers")]


# --------------------------------------------------------------------------- #
# Posts that are not there any more
# --------------------------------------------------------------------------- #
def test_a_removed_account_does_not_end_the_numbers_of_the_others(
    page: Page, fake: FakeServices
) -> None:
    there, *removed = page.sends((6, "fb"), *((part, "li") for part in range(1, 6)))
    for post in (there, *removed):
        fake.post_is_out(post, _day(3), **SEEN)
    page.save()
    fake.post_is_out(there, _day(3), impressions=700, clicks=12)
    page.remove("li")
    page.asks()
    seen = page.look()
    assert _numbers(seen) == {"social-6-v1": (700, 12)}
    assert _why(seen) == [(f"social-{part}-v1", "account_gone") for part in (5, 4, 3, 2, 1)]
    assert page.asks() == ["6 posts", "account", "channels", "1 posts"]
    # Their last numbers stay, and the preview says so.
    assert [seen.stays(part) for part in seen.found.parts] == [True] * 5 + [False]
    page.save()
    assert _shown(page) == {"Facebook": (700, 12), "LinkedIn": (2500, 50)}


def test_drafts_that_somebody_deleted_are_left_out_the_next_time(
    page: Page, fake: FakeServices
) -> None:
    """Deleting a draft is how a person says no, so that must not end the numbers for good."""
    out, *drafts = page.sends(*((part, "li") for part in range(1, 7)))
    fake.post_is_out(out, _day(3), **SEEN)
    page.delete(*drafts)
    page.world.now += timedelta(minutes=5)
    page.asks()
    with pytest.raises(ResultSourceError) as failed:
        page.look()
    assert str(failed.value) == (
        "Buffer does not have 4 of these posts any more, and there can be more. Ask again: "
        "these 4 are left out then."
    )
    assert page.asks() == ["6 posts", "account", "channels", "5 posts", "4 posts", "3 posts"]
    seen = page.look()
    assert _numbers(seen) == {"social-1-v1": (500, 10)}
    assert _why(seen) == [(f"social-{part}-v1", "gone") for part in (6, 5, 4, 3, 2)]
    # The channels are kept for two minutes, as when a post is sent.
    assert page.asks() == ["2 posts", "1 posts"]
    assert _why(page.look()) == _why(seen)
    assert page.asks() == ["1 posts"]


def test_as_many_missing_posts_as_repeats_do_no_harm(page: Page, fake: FakeServices) -> None:
    *drafts, out = page.sends(*((part, "li") for part in range(1, 5)))
    page.delete(*drafts)
    fake.post_is_out(out, _day(3), **SEEN)
    assert len(_why(page.look())) == 3
    # And four of four are no reason to stop either: nothing is left to ask for.
    page.sources = Page(page.world).sources
    page.delete(out)
    seen = page.look()
    assert (seen.found.rows, len(_why(seen))) == ([], 4)


def test_the_most_requests_that_one_answer_takes(page: Page, fake: FakeServices) -> None:
    """docs/FREE_TIER_POLICY.md has this number."""
    out, *drafts, removed = page.sends((1, "fb"), (2, "fb"), (3, "fb"), (4, "fb"), (5, "li"))
    fake.post_is_out(out, _day(3), **SEEN)
    page.delete(*drafts)
    page.remove("li")
    page.asks()
    seen = page.look()
    assert _numbers(seen) == {"social-1-v1": (500, 10)}
    assert [reason for _, reason in _why(seen)] == ["account_gone", "gone", "gone", "gone"]
    assert len(page.asks()) == 7
    # What is gone is known now. The post of the removed account is asked for again.
    assert _why(page.look()) == _why(seen)
    assert page.asks() == ["2 posts", "1 posts"]
    # The tenth request is the last one within an hour. An answer that ends there is none.
    with pytest.raises(TooManyQuestionsError, match="Buffer got 10 requests from you"):
        page.look()
    assert page.asks() == ["2 posts"]


def test_a_missing_post_is_asked_for_again_after_a_day(page: Page, fake: FakeServices) -> None:
    (post,) = page.sends((1, "li"))
    fake.post_is_out(post, _day(3), **SEEN)
    kept, fake.posts = fake.posts, []
    assert _why(page.look()) == [("social-1-v1", "gone")]
    fake.posts = kept
    page.clock.now += 23 * 3600
    assert _why(page.look()) == [("social-1-v1", "gone")]
    page.clock.now += 3600
    assert _numbers(page.look()) == {"social-1-v1": (500, 10)}


def test_the_list_of_missing_posts_has_an_end(
    page: Page, fake: FakeServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(results_buffer, "MOST_GONE", 2)
    page.sends((1, "li"), (2, "li"), (3, "li"))
    fake.posts = []
    assert len(_why(page.look())) == 3
    page.asks()
    assert len(_why(page.look())) == 3
    # The first of the three is not known any more. Buffer says again that it does not have it.
    assert page.asks() == ["1 posts"]


def test_a_post_that_buffer_does_not_show_is_named_and_asked_for_again(
    page: Page, fake: FakeServices
) -> None:
    ids = page.sends(*((part, "li") for part in range(1, 6)))
    for post in ids:
        fake.post_is_out(post, _day(3), **SEEN)
    fake.hidden = {ids[0]}
    seen = page.look()
    assert (len(seen.found.rows), _why(seen)) == (4, [("social-1-v1", "hidden")])
    fake.hidden = set()
    assert _why(page.look()) == []
    fake.hidden = set(ids)
    with pytest.raises(ResultSourceError) as failed:
        page.look()
    assert str(failed.value).startswith(
        "Buffer does not show 4 of these posts to this key, and there can be more. The key "
        "needs the permissions account:read"
    )


def test_without_the_channels_there_is_no_answer(page: Page, fake: FakeServices) -> None:
    ids = page.sends((1, "li"), (2, "li"))
    fake.post_is_out(ids[0], _day(3), **SEEN)
    page.delete(ids[1])
    page.world.now += timedelta(minutes=5)
    fake.before = lambda operation: (
        fake.asked_trouble.append(Trouble(200, refused("FORBIDDEN")))
        if operation == "channels"
        else None
    )
    with pytest.raises(ResultSourceError, match="Buffer does not allow this"):
        page.look()


# --------------------------------------------------------------------------- #
# When a service fails
# --------------------------------------------------------------------------- #
def _fails(fake: FakeServices, *operations: str, trouble: Trouble) -> None:
    """Each of these fails once, whenever it is asked."""
    left = list(operations)

    def before(operation: str) -> None:
        if operation in left:
            left.remove(operation)
            fake.asked_trouble.append(trouble)

    fake.before = before


def test_an_answer_of_which_a_part_failed_is_none(
    page: Page, fake: FakeServices, caplog: pytest.LogCaptureFixture
) -> None:
    ids = page.mails(1, 2, 3)
    for email in ids:
        fake.email_is_out(email, _day(3), sent=70, clickers=5)
    broken = f"GET /emailCampaigns/{ids[1]}"
    _fails(fake, *[broken] * 3, trouble=Trouble(503, {"message": "busy at 192.0.2.17"}))
    page.asks()
    with (
        caplog.at_level(logging.INFO),
        pytest.raises(ResultSourceError, match=r"^Brevo answered HTTP 503\. Try again later\.$"),
    ):
        page.look("brevo")
    # The newest first. A failure that can pass is tried again, twice in one answer.
    assert page.asks() == [f"GET /emailCampaigns/{ids[2]}", broken, broken, broken]
    assert page.clock.pauses == [1, 3]
    assert "Brevo gave no results: Brevo answered HTTP 503." in caplog.text
    assert "192.0.2.17" not in caplog.text
    assert page.view().imports == ()
    # Two failures in all are not too many, wherever they are.
    _fails(fake, *[f"GET /emailCampaigns/{email}" for email in ids[:2]], trouble=Trouble(502))
    assert len(page.look("brevo").found.rows) == 3
    assert page.clock.pauses == [1, 3, 1, 3]


def test_the_second_half_of_many_posts_can_fail_too(
    page: Page, fake: FakeServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(results_buffer, "MAX_POSTS", 2)
    ids = page.sends(*((part, "li") for part in range(1, 4)))
    for post in ids:
        fake.post_is_out(post, _day(3), **SEEN)
    _fails(fake, *["p0 post"] * 3, trouble=Trouble(200, refused("UNEXPECTED")))
    page.asks()
    with pytest.raises(ResultSourceError, match="^Buffer reported an error. Try again later."):
        page.look()
    assert page.asks() == ["2 posts", "1 posts", "1 posts", "1 posts"]
    assert len(page.look().found.rows) == 3


@pytest.mark.parametrize(
    ("trouble", "words"),
    [
        (
            Trouble(429, {"message": "slow down"}, {"Retry-After": "600"}),
            "Brevo takes no more requests at the moment. Ask again in 10 minutes. "
            "Brevo says: slow down",
        ),
        (
            Trouble(429, {}),
            "Brevo takes no more requests at the moment. Try again later.",
        ),
        (Trouble(200, {"id": 11}), "Brevo gave an answer that this version cannot read."),
        (Trouble(401, {"message": "Key not found"}), "Brevo refused the key."),
    ],
)
def test_a_failure_that_does_not_pass_is_not_tried_again(
    page: Page, fake: FakeServices, trouble: Trouble, words: str
) -> None:
    page.mails(1, 2)
    page.asks()
    fake.asked_trouble.append(trouble)
    with pytest.raises(ResultSourceError) as failed:
        page.look("brevo")
    assert str(failed.value).startswith(words)
    assert (len(page.asks()), page.clock.pauses) == (1, [])


def test_an_answer_does_not_take_for_ever(page: Page, fake: FakeServices) -> None:
    page.mails(1, 2, 3)
    page.asks()

    def slow(operation: str) -> None:
        page.clock.now += 31

    fake.before = slow
    with pytest.raises(ResultSourceError, match="Brevo needed more than a minute"):
        page.look("brevo")
    assert len(page.asks()) == 2


# --------------------------------------------------------------------------- #
# Older answers and files
# --------------------------------------------------------------------------- #
def test_the_same_answer_twice_and_a_newer_one(page: Page, fake: FakeServices) -> None:
    (post,) = page.sends((1, "li"))
    fake.post_is_out(post, _day(3), **SEEN)
    page.save()
    seen = page.look()
    assert seen.same is not None and (seen.same.name, seen.replaced) == ("Buffer", 1)
    with pytest.raises(ConflictError, match="here already"):
        page.sources.save(ME, page.world.campaign, "buffer", None, seen.fingerprint)
    fake.post_is_out(post, _day(3), impressions=900, clicks=15)
    newer = page.look()
    assert (newer.same, newer.replaced, newer.dropped) == (None, 1, ())
    # What is saved is what was seen, also if Buffer has other numbers by now.
    fake.post_is_out(post, _day(3), impressions=950, clicks=16)
    page.sources.save(ME, page.world.campaign, "buffer", None, newer.fingerprint)
    assert _shown(page) == {"LinkedIn": (900, 15)}
    assert len(page.view().imports) == 1


def test_a_post_without_a_new_number_keeps_the_last_one(page: Page, fake: FakeServices) -> None:
    ids = page.sends((1, "li"), (2, "li"), (3, "li"))
    for post in ids[:2]:
        fake.post_is_out(post, _day(3), **SEEN)
    page.save()
    page.delete(ids[0])
    fake.post_is_out(ids[2], _day(5), impressions=30, clicks=1)
    seen = page.look()
    ((gone, why),) = seen.found.left_out
    assert (why.reason, seen.stays(gone), seen.replaced, seen.dropped) == ("gone", True, 1, ())
    page.save()
    assert _shown(page) == {"LinkedIn": (1030, 21)}
    # A draft never had a number, so none stays.
    page.sends((4, "li"))
    page.sends((1, "li"))
    seen = page.look()
    assert [(why.reason, seen.stays(part)) for part, why in seen.found.left_out] == [
        ("not_out", False),
        ("not_out", False),
        ("gone", True),
    ]


def test_the_number_of_a_post_goes_if_another_one_of_the_text_takes_its_place(
    page: Page, fake: FakeServices
) -> None:
    """Two posts of one text in one channel share a place. The preview says it before."""
    first, second = page.sends((1, "li"), (1, "li"))
    fake.post_is_out(first, _day(3), **SEEN)
    fake.post_is_out(second, _day(5), impressions=300, clicks=6)
    page.save()
    assert _shown(page) == {"LinkedIn": (800, 16)}
    assert page.look().dropped == ()
    page.delete(first)
    seen = page.look()
    ((gone, why),) = seen.found.left_out
    assert (why.reason, seen.stays(gone)) == ("gone", False)
    assert [(d.tag, d.channel, d.day, d.text.part.label) for d in seen.dropped] == [
        ("social-1-v1", "LinkedIn", date(2026, 12, 3), "Cold water, day 1.")
    ]
    page.save()
    assert _shown(page) == {"LinkedIn": (300, 6)}


def test_two_accounts_of_a_network_share_the_place_of_a_text(
    page: Page, fake: FakeServices
) -> None:
    ids = page.sends((1, "fb"), (1, "group"))
    for post in ids:
        fake.post_is_out(post, _day(3), **SEEN)
    page.save()
    assert _shown(page) == {"Facebook": (1000, 20)}
    page.remove("group")
    seen = page.look()
    ((removed, why),) = seen.found.left_out
    assert (removed.account, why.reason) == ("Cold water on Facebook", "account_gone")
    # Both went out on one day, so nothing says which of the two numbers is the lost one.
    assert not seen.stays(removed)
    assert [(d.tag, d.channel, d.day) for d in seen.dropped] == [
        ("social-1-v1", "Facebook", date(2026, 12, 3))
    ]
    page.save()
    assert _shown(page) == {"Facebook": (500, 10)}


def test_a_file_for_the_same_channel_gets_a_notice(page: Page, fake: FakeServices) -> None:
    page.file(
        "Day,Channel,Ad content,Impressions,Clicks,Spend\n"
        "2026-12-03,LinkedIn,,10000,100,50\n"
        "2026-12-03,Google Ads,one,900,9,5\n"
        "2026-12-03,google ads,two,1,0,0\n"
        "2026-12-03,Billboard,,0,0,70\n"
    )
    (post,) = page.sends((1, "li"))
    fake.post_is_out(post, _day(3), **SEEN)
    seen = page.look()
    assert seen.overlaps == (Overlap("buffer", "Buffer", "LinkedIn", "LinkedIn", ()),)
    # The same can be in the file under another name, so all channels with such numbers are there.
    assert [name.casefold() for name in seen.file_channels] == ["google ads", "linkedin"]
    # Buffer reports no costs. So the page has no total of them while its numbers count.
    assert seen.incomplete == ("spend", "cpc")
    assert seen.replaced == 0
    page.save()
    total = page.view().total
    assert total is not None
    assert (total.impressions, total.clicks, total.spend) == (11_401, 119, None)
    assert page.look().incomplete == ()  # they are so already


def test_an_email_takes_the_total_of_impressions_away(page: Page, fake: FakeServices) -> None:
    page.file(LINKEDIN)
    (email,) = page.mails(1)
    fake.email_is_out(email, _day(3), sent=70, clickers=5)
    seen = page.look("brevo")
    assert (seen.overlaps, seen.file_channels) == ((), ("LinkedIn",))
    assert seen.incomplete == ("impressions", "spend", "ctr", "cpc")


def test_an_answer_without_a_number_is_not_saved(page: Page) -> None:
    page.sends((1, "li"))
    seen = page.look()
    assert (seen.found.rows, seen.same, seen.incomplete) == ([], None, ())
    with pytest.raises(ConfigurationError, match="no number in this answer"):
        page.sources.save(ME, page.world.campaign, "buffer", None, seen.fingerprint)
    assert page.view().imports == ()


# --------------------------------------------------------------------------- #
# Whose posts, and how many
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("person", [None, "Eve"])
def test_another_tenant_finds_nothing(page: Page, fake: FakeServices, person: str | None) -> None:
    """Neither with a key nor as a member of another team."""
    other = OTHER.model_copy(update={"person": person})
    (post,) = page.sends((1, "li"))
    fake.post_is_out(post, _day(3), **SEEN)
    seen = page.look()
    page.asks()
    with pytest.raises(NotFoundError, match="Campaign"):
        page.look(scope=other)
    with pytest.raises(NotFoundError, match="Campaign"):
        page.sources.save(other, page.world.campaign, "buffer", None, seen.fingerprint)
    # The same texts under the same names, but nothing of them was sent.
    theirs = campaign_data.campaign(page.world.platform, scope=other, social=_calendar())
    empty = page.sources.look(other, theirs, "buffer")
    assert isinstance(empty, TotalsPreview)
    assert (empty.found.parts, empty.found.more) == ((), 0)
    assert page.asks() == []  # nobody has to be asked for that


def test_the_newest_posts_are_asked_for_and_the_rest_is_counted(
    page: Page, fake: FakeServices
) -> None:
    channels = ("li", "x", "fb")
    ids = page.sends((1, "group"), *((part, name) for name in channels for part in range(1, 21)))
    for post in ids:
        fake.post_is_out(post, _day(3), **SEEN)
    page.asks()
    seen = page.look()
    assert (len(seen.found.rows), seen.found.more) == (60, 1)
    assert page.asks() == ["30 posts", "30 posts"]
    assert [source._reader.most for source in page.sources._sources.values()] == [60, 20]


def test_requests_are_counted_and_not_questions(page: Page, fake: FakeServices) -> None:
    page.mails(1, 2, 3)
    page.count("brevo", Quota(tenant=5, server=7))
    page.look("brevo")
    page.asks()
    page.clock.now += 600
    with pytest.raises(TooManyQuestionsError) as refusal:
        page.look("brevo")
    assert str(refusal.value) == (
        "This takes 3 requests to Brevo, and you have 2 left within an hour. Ask again in "
        "50 minutes."
    )
    assert (refusal.value.retry_after, page.asks()) == (3000, [])  # not even one of them


def test_the_requests_to_buffer_stay_below_its_limit_of_30_days(
    page: Page, fake: FakeServices
) -> None:
    """1,000 in 30 days for a channel, and no counter in memory holds for so long."""
    page.sends((1, "li"))
    for hour in range(3):
        for _ in range(10):
            page.look()
        if hour < 2:
            with pytest.raises(TooManyQuestionsError, match="10 requests from you within an hour"):
                page.look()
            page.clock.now += 3600
    with pytest.raises(TooManyQuestionsError) as refusal:
        page.look()
    assert str(refusal.value) == (
        "Buffer got 30 requests from this server within 24 hours, which is the limit for all "
        "who use it. Ask again in 22 hours."
    )
    quota = page.sources._sources["buffer"].quota
    assert quota.server * 30 * 86_400 / quota.server_s < 1000


def test_on_a_shared_server_one_key_cannot_use_up_the_day_of_buffer(page: Page) -> None:
    """With 10 an hour and nothing else, three hours of one key were the day of everybody."""
    quota = page.sources._sources["buffer"].quota
    assert quota.tenant_long is not None and quota.tenant_long * 2 <= quota.server
    clock = Clock()
    questions = Questions("Buffer", quota, alone=lambda: False, clock=clock)
    for _ in range(10):
        questions.count(ME)
    clock.now += 3600
    for _ in range(5):
        questions.count(ME)
    with pytest.raises(TooManyQuestionsError) as refusal:
        questions.count(ME)
    assert str(refusal.value) == (
        "Buffer got 15 requests from you within 24 hours, which is the limit. Ask again in "
        "23 hours."
    )
    for _ in range(10):
        questions.count(OTHER)  # the other half of the day is left for the others
    # Whoever uses a computer alone has the whole day.
    alone = Questions("Buffer", quota, clock=clock)
    for _ in range(3):
        for _ in range(10):
            alone.count(ME)
        clock.now += 3600
    with pytest.raises(TooManyQuestionsError, match="from this server within 24 hours"):
        alone.count(ME)


def test_a_repeat_counts_like_every_request(page: Page, fake: FakeServices) -> None:
    page.mails(1, 2)
    page.count("brevo", Quota(tenant=3, server=9))
    _fails(fake, *["GET /emailCampaigns/12"] * 2, trouble=Trouble(502))
    page.asks()
    with pytest.raises(TooManyQuestionsError, match="Brevo got 3 requests from you"):
        page.look("brevo")
    assert len(page.asks()) == 3


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
def test_only_what_has_a_key_can_be_asked(world: World, fake: FakeServices) -> None:
    problem = "CF_BUFFER_API_KEY has a character that no key has."
    page = Page(world, Clients(None, fake.brevo(), ((BUFFER, problem),)))
    assert [(s.id, s.name, s.counts, s.problem) for s in page.sources.states()] == [
        ("buffer", "Buffer", "totals", problem),
        ("brevo", "Brevo", "totals", None),
    ]
    with pytest.raises(ConfigurationError, match="no key has"):
        page.look()
    assert Page(world, Clients()).sources.states() == ()
    with pytest.raises(NotFoundError, match="No service 'buffer'"):
        Page(world, Clients()).look()


def test_totals_have_no_days(page: Page) -> None:
    today = datetime.now(timezone.utc).date()
    with pytest.raises(ConfigurationError, match="Buffer gives the total of each post"):
        page.sources.look(ME, page.world.campaign, "buffer", Asked(today, today))
