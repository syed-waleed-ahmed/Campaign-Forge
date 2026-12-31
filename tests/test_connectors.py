"""Posts for Buffer and emails for Brevo: what may go, when it is sent again and when never."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock_time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.domain.activity import ActivityKind
from campaign_forge.domain.campaign import CampaignDates
from campaign_forge.domain.delivery import Delivery, DeliveryMode, DeliveryStatus, Destination
from campaign_forge.exceptions import ConflictError, NotFoundError, ServiceError, StorageError
from campaign_forge.services import Platform
from campaign_forge.services.connectors import Clients, ConnectorService
from campaign_forge.services.deliveries import RETRY_AFTER
from campaign_forge.services.publishing import PublishingService
from campaign_forge.storage import Database, DeliveryStore, deliveries
from campaign_forge.storage.migrations import MIGRATIONS
from campaign_forge.storage.snapshot import snapshot
from campaign_forge.tools import outgoing
from campaign_forge.tools.outgoing import InDoubtError
from tests import campaign_data
from tests.campaign_data import ME, OTHER
from tests.fake_services import (
    BREVO_KEY,
    BUFFER_KEY,
    NEW_ADDRESS,
    FakeServices,
    Trouble,
    fake_services,
    refused,
)

WAITING, DELIVERED, FAILED, UNKNOWN = DeliveryStatus
BOTH = (Destination.BUFFER, Destination.BREVO)
LANDING = "https://ecosip.example/bottle"
LIMIT_REACHED = {"__typename": "LimitReachedError", "message": "You have 10 scheduled posts"}


def _social(*platforms: str, caption: str = "Cold water, all day.", kind: str = "post") -> Any:
    return {
        "weeks": 1,
        "posts": [
            {
                "platform": platform,
                "day": number,
                "format": kind,
                "caption": caption,
                "hashtags": ["#coldwater", "#ecosip"],
                "visual_idea": "The bottle in the sun",
            }
            for number, platform in enumerate(platforms, 1)
        ],
    }


class World:
    """A platform with an approved calendar and an approved sequence of emails, and a clock.

    Post 1 is for LinkedIn, 2 for Instagram, 3 for X and 4 for Facebook. The campaign starts in
    three days.
    """

    def __init__(self, folder: Path, fake: FakeServices, **texts: Any) -> None:
        self.fake = fake
        self.platform = campaign_data.platform(folder)
        self.now = datetime.now(timezone.utc)
        self.start = self.now.date() + timedelta(days=3)
        texts.setdefault("social", _social("LinkedIn", "Instagram", "X", "Facebook"))
        self.campaign = campaign_data.campaign(self.platform, **texts)
        self.platform.results.set_landing_url(ME, self.campaign, LANDING)
        self.set_start(self.start)
        self.social, self.email = (
            campaign_data.item_id(self.platform, self.campaign, name)
            for name in ("social", "email")
        )
        self.approve()
        self.store = DeliveryStore(self.platform._database)
        self.service = self.restarted()

    def restarted(self, clients: Clients | None = None) -> ConnectorService:
        """The service as a new process has it, on the same database."""
        return ConnectorService(
            self.store,
            clients or self.fake.clients(),
            self.platform._approved_text,
            self.platform.publishing,
            clock=lambda: self.now,
        )

    def set_start(self, start: date | None) -> None:
        revision = self.platform.campaigns.view(ME, self.campaign).campaign.revision
        self.platform.campaigns.update(
            ME, self.campaign, revision=revision, dates=CampaignDates(start=start)
        )

    def approve(self) -> None:
        for item in (self.social, self.email):
            self.platform.launch.approve(ME, self.campaign, item, version=1)

    def at(self, part: int, hour: int = 8) -> datetime:
        """An hour on the day of a post."""
        day = self.start + timedelta(days=part - 1)
        return datetime.combine(day, clock_time(hour), timezone.utc)

    def post(self, channel: str = "li", part: int = 1, scope: Scope = ME, **values: Any) -> Any:
        ids = (scope, self.campaign, self.social, values.pop("version", 1), part)
        return self.service.send_post(*ids, channel_id=channel, **values)

    def mail(self, part: int = 1, sender: int = 7, scope: Scope = ME, **values: Any) -> Any:
        ids = (scope, self.campaign, self.email, values.pop("version", 1), part)
        return self.service.send_email(*ids, sender_id=sender, **values)

    def choices(self, part: int = 1) -> dict[str, Any]:
        offer = self.service.post_offer(ME, self.campaign, self.social, 1, part)
        return {choice.channel.id: choice for choice in offer.choices}

    def last(self) -> Delivery:
        return self.store.page(ME, limit=1)[0]

    def sent(self) -> Delivery:
        """Make one attempt, and say what became of it."""
        assert self.service.send_next()
        return self.last()


@pytest.fixture
def fake() -> Iterator[FakeServices]:
    with fake_services() as services:
        yield services


@pytest.fixture
def world(tmp_path: Path, fake: FakeServices) -> Iterator[World]:
    built = World(tmp_path, fake)
    yield built
    built.platform.close()


# --------------------------------------------------------------------------- #
# What the person sees first
# --------------------------------------------------------------------------- #
def test_the_offer_shows_exactly_what_buffer_gets(world: World, fake: FakeServices) -> None:
    offer = world.service.post_offer(ME, world.campaign, world.social, 1, 1)
    assert offer.text.startswith("Cold water, all day.\n\n#coldwater #ecosip\n\nhttps://ecosip")
    tags = parse_qs(urlsplit(offer.entry.link).query)
    assert (tags["utm_content"], tags["utm_source"]) == (["social-1-v1"], ["linkedin"])
    assert (offer.entry.date, offer.picture) == (world.start, "The bottle in the sun")
    # The channel of its network comes first.
    assert [choice.fits for choice in offer.choices] == [True, False, False, False, False, False]
    assert offer.choices[0].name == "EcoSip on LinkedIn"
    assert fake.posts == []

    world.post()
    assert world.sent().status is DELIVERED
    assert fake.posts[0]["asked"]["text"] == offer.text


def test_only_what_buffer_can_publish_can_be_planned(world: World) -> None:
    choices = world.choices()
    assert choices["li"].only_draft == () and choices["li"].limit == 3000
    assert choices["ig"].only_draft == (
        "Instagram needs a picture or a video, and this app makes none.",
    )
    assert "reminds you" in choices["group"].notes[0] and choices["fb"].notes == ()
    # X counts a link as 23 characters.
    offer = world.service.post_offer(ME, world.campaign, world.social, 1, 1)
    assert choices["x"].length == len(offer.text) - len(offer.entry.link) + 23
    with pytest.raises(ConflictError, match="only be a draft. Instagram needs a picture"):
        world.post("ig", 2, due_at=world.at(2))
    assert world.post("ig", 2).mode is DeliveryMode.DRAFT


def test_a_text_that_is_too_long_for_a_network_can_only_be_a_draft(
    tmp_path: Path, fake: FakeServices
) -> None:
    social = _social("X", "X", "X", caption="c" * 260, kind="Story")
    world = World(tmp_path, fake, social=social)
    choices = world.choices()
    # 260, two line breaks, 18 of the hashtags, two line breaks and 23 of the link.
    assert choices["x"].only_draft == ("It is 25 characters longer than X allows.",)
    assert choices["li"].only_draft == ()
    assert "planned as a story" in choices["fb"].notes[0] and choices["li"].notes == ()
    world.platform.close()


def test_a_text_of_the_demo_can_only_be_a_draft(tmp_path: Path, fake: FakeServices) -> None:
    world = World(tmp_path, fake, provider="fake")
    assert "offline demo" in world.choices()["li"].only_draft[0]
    with pytest.raises(ConflictError, match="offline demo"):
        world.post(due_at=world.at(1))
    email = world.service.email_offer(ME, world.campaign, world.email, 1, 1)
    assert "offline demo" in email.notes[0]
    world.platform.close()


def test_a_post_is_planned_for_its_own_day(world: World, fake: FakeServices) -> None:
    for days in (-2, 2):
        with pytest.raises(ConflictError, match="not on the day"):
            world.post(due_at=world.at(1) + timedelta(days=days))
    # Far from UTC a day begins up to 14 hours earlier and ends 12 hours later.
    first, last = world.at(1, 0) - timedelta(hours=14), world.at(2, 11)
    assert world.post(due_at=first).due_at == first
    assert world.post("fb", due_at=last).due_at == last

    world.now = world.at(1, 12)
    with pytest.raises(ConflictError, match="This time has passed"):
        world.post("x", due_at=world.at(1, 11))
    world.now = world.at(2, 23)
    assert world.choices()["x"].only_draft == ("Its day has passed.",)
    world.set_start(None)
    assert "no first day" in world.choices()["x"].only_draft[0]
    assert world.post("x").mode is DeliveryMode.DRAFT


def test_a_channel_that_does_not_work_takes_nothing(world: World, fake: FakeServices) -> None:
    fake.channels[0]["isDisconnected"] = True
    fake.channels[3]["isLocked"] = True
    assert "Connect it again" in str(world.choices()["li"].problem)
    for channel, why in (("li", "lost the connection"), ("x", "locked"), ("gone", "any more")):
        with pytest.raises(ConflictError, match=why):
            world.post(channel)


def test_an_account_without_channels_is_asked_again_at_once(
    world: World, fake: FakeServices
) -> None:
    channels, fake.channels = fake.channels, []
    assert world.choices() == {}
    fake.channels = channels  # the person connects them in the other window
    assert len(world.choices()) == 6


def test_channels_and_senders_are_asked_for_once_in_two_minutes(
    world: World, fake: FakeServices
) -> None:
    for _ in range(3):
        world.choices()
        world.service.email_offer(ME, world.campaign, world.email, 1, 1)
    world.post()
    assert fake.asked == ["account", "channels", "GET /senders"]
    world.now += timedelta(minutes=2)
    world.choices()
    assert fake.asked[3:] == ["account", "channels"]


def test_the_offer_of_an_email(tmp_path: Path, fake: FakeServices) -> None:
    emails = campaign_data.EMAILS
    first = {**emails["emails"][0], "body": "Hello {{first_name}},\n\n<b>cold</b> water."}
    world = World(tmp_path, fake, emails={**emails, "emails": [first, *emails["emails"][1:]]})
    offer = world.service.email_offer(ME, world.campaign, world.email, 1, 1)
    assert (offer.subject, offer.preview_text) == ("Letter 1", "A quick note")
    assert "<b>" not in offer.html and "Take a look" in offer.html
    assert "{{first_name}}" in offer.notes[0] and "in its own way" in offer.notes[0]
    assert [sender.id for sender in offer.senders] == [7]  # the other one is not confirmed

    with pytest.raises(ConflictError, match="does not send from this address"):
        world.mail(sender=8)
    delivery = world.mail()
    assert (delivery.target_name, delivery.mode) == (
        "EcoSip <hello@ecosip.example>",
        DeliveryMode.DRAFT,
    )
    assert (world.sent().status, world.last().remote_id) == (DELIVERED, "11")
    asked = fake.emails[0]["asked"]
    assert asked["name"] == "Summer sale: Letter 1 (email-1-v1)"
    assert (asked["subject"], asked["previewText"]) == ("Letter 1", "A quick note")
    assert "utm_content=email-1-v1" in asked["htmlContent"]
    assert "display:none" not in asked["htmlContent"]  # Brevo puts the preview text in
    world.platform.close()


def test_each_service_takes_its_own_kind(world: World) -> None:
    ids = (ME, world.campaign)
    with pytest.raises(ConflictError, match="Buffer takes only posts"):
        world.service.post_offer(*ids, world.email, 1, 1)
    with pytest.raises(ConflictError, match="Brevo takes only emails"):
        world.service.send_email(*ids, world.social, 1, 1, sender_id=7)
    with pytest.raises(NotFoundError, match="no part 9"):
        world.post(part=9)


# --------------------------------------------------------------------------- #
# Sending
# --------------------------------------------------------------------------- #
def test_a_draft_and_a_planned_post(world: World, fake: FakeServices) -> None:
    draft = world.post()
    assert (draft.status, draft.mode, draft.part) == (WAITING, DeliveryMode.DRAFT, 1)
    assert fake.posts == []  # nothing is sent while the person waits
    world.now += timedelta(seconds=1)
    planned = world.post("fb", 4, due_at=world.at(4))
    assert world.service.send_next() and world.service.send_next()
    assert not world.service.send_next()

    assert [post["status"] for post in fake.posts] == ["draft", "scheduled"]
    assert fake.posts[1]["dueAt"] == f"{world.at(4):%Y-%m-%dT%H:%M:%S}.000Z"
    found = {delivery.id: delivery for delivery in world.service.sent(ME, world.campaign)}
    assert (found[draft.id].status, found[draft.id].remote_id) == (DELIVERED, "post-1")
    assert found[planned.id].mode is DeliveryMode.SCHEDULED
    assert (found[planned.id].due_at, found[planned.id].remote_id) == (world.at(4), "post-2")

    entries, _ = world.platform.reviews.activity(ME, world.campaign, limit=2)
    assert [(e.kind, e.destination, e.part, e.status, e.note) for e in entries] == [
        (ActivityKind.TEXT_DELIVERED, "buffer", 4, "scheduled", "EcoSip Bottles on Facebook"),
        (ActivityKind.TEXT_DELIVERED, "buffer", 1, "draft", "EcoSip on LinkedIn"),
    ]


def test_nothing_goes_there_twice_by_accident(world: World, fake: FakeServices) -> None:
    first = world.post()
    with pytest.raises(ConflictError, match="is on its way there. Nothing was sent a second"):
        world.post()  # a second click
    assert world.sent().status is DELIVERED
    with pytest.raises(ConflictError, match="Post 1 of version 1 is there already"):
        world.post()  # another tab, which has not seen it
    assert world.choices()["li"].past.there.id == first.id
    assert world.choices()["fb"].past.there is world.choices(2)["li"].past.there is None
    world.now += timedelta(minutes=1)
    world.post("fb")  # another channel gets its own
    world.post(part=2)

    again = world.post(after=first.id)  # the person wants a second one
    with pytest.raises(ConflictError):
        world.post(after=first.id)  # but only one
    assert again.id != first.id
    while world.service.send_next():
        pass
    assert len(fake.posts) == 4
    # The list has the last one of each.
    assert first.id not in {d.id for d in world.service.sent(ME, world.campaign)}

    world.now += timedelta(minutes=5)
    email = world.mail()
    assert world.sent().status is DELIVERED
    fake.senders[1] = {**fake.senders[1], "active": True}
    world.now += timedelta(minutes=5)
    with pytest.raises(ConflictError, match="Email 1 of version 1 is there"):
        world.mail(sender=8)  # one draft, whoever sends it
    assert world.mail(sender=8, after=email.id).target == "8"


def test_two_clicks_at_the_same_moment(world: World) -> None:
    world.choices()
    ready = threading.Barrier(4)
    results: list[DeliveryStatus | None] = []

    def click() -> None:
        ready.wait()
        try:
            results.append(world.post().status)
        except ConflictError:
            results.append(None)

    threads = [threading.Thread(target=click) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(WAITING) == 1 and results.count(None) == 3


def test_only_what_a_person_approved_is_sent(world: World, fake: FakeServices) -> None:
    world.post()
    world.platform.launch.withdraw(ME, world.campaign, world.social, version=1)
    failed = world.sent()
    assert failed.status is FAILED and "no longer approved" in failed.error
    with pytest.raises(ConflictError, match="Version 1 is not approved"):
        world.post()
    with pytest.raises(ConflictError, match="Version 1 is not approved"):
        world.choices()
    world.approve()
    world.now += timedelta(minutes=1)
    world.post()  # what failed is not there, so it may be sent
    revision = world.platform.campaigns.view(ME, world.campaign).campaign.revision
    brief = campaign_data.BRIEF.model_copy(update={"tone": "Loud"})
    world.platform.campaigns.update(ME, world.campaign, revision=revision, brief=brief)
    assert "no longer approved" in world.sent().error
    assert fake.posts == []


def test_an_approval_that_goes_while_buffer_answers_stops_the_post(
    world: World, fake: FakeServices
) -> None:
    world.post()
    world.now += timedelta(minutes=2)  # so the sender asks Buffer for its channels again

    def withdraw(operation: str) -> None:
        if operation == "channels":
            fake.before = None
            world.platform.launch.withdraw(ME, world.campaign, world.social, version=1)

    fake.before = withdraw
    failed = world.sent()
    assert fake.before is None  # Buffer was asked, and the approval went meanwhile
    assert failed.status is FAILED and "no longer approved" in failed.error
    assert fake.posts == []


def test_what_changed_after_it_was_sent_off_does_not_leave(
    world: World, fake: FakeServices
) -> None:
    """The link of a campaign is not a part of what is approved, and it can change."""
    world.post(due_at=world.at(1))
    world.mail()
    world.platform.results.set_landing_url(ME, world.campaign, f"{LANDING}-2")
    assert world.service.send_next() and world.service.send_next()
    assert fake.posts == [] and fake.emails == []
    for delivery in world.store.page(ME, limit=2):
        assert delivery.status is FAILED
        assert delivery.error.startswith("Not sent: its words or its link are no longer")
    # The person opens them again, sees the other link, and sends them.
    world.now += timedelta(seconds=1)
    world.post(due_at=world.at(1))
    world.mail()
    assert world.service.send_next() and world.service.send_next()
    assert "/bottle-2?" in fake.posts[0]["asked"]["text"]
    assert "/bottle-2?" in fake.emails[0]["asked"]["htmlContent"]


@pytest.mark.parametrize("what", ["post", "mail"])
def test_the_departure_is_noted_before_the_request_arrives(
    world: World, fake: FakeServices, what: str
) -> None:
    """Else a server that stops in the middle of it would send it a second time."""
    getattr(world, what)()
    seen: list[tuple[str, int]] = []

    def look(operation: str) -> None:
        if operation in ("mutation createPost", "POST /emailCampaigns"):
            with world.platform._database.read() as conn:
                rows = conn.execute("SELECT status, sending FROM webhook_deliveries")
                seen.extend((row[0], row[1]) for row in rows)

    fake.before = look
    assert world.sent().status is DELIVERED
    assert seen == [("waiting", 1)]


def test_a_draft_that_buffer_does_not_keep_as_one_is_shown(
    world: World, fake: FakeServices
) -> None:
    """A real account kept it as a draft on 2026-12-30. If Buffer ever does not, a person
    has to know at once."""
    world.post()
    made = {"__typename": "PostActionSuccess", "post": {"id": "post-7", "status": "scheduled"}}
    fake.trouble.append(Trouble(200, {"data": {"createPost": made}}))
    unknown = world.sent()
    assert (unknown.status, unknown.remote_id) == (UNKNOWN, "post-7")
    assert unknown.error == (
        "Buffer made this post, but calls it scheduled and not a draft. Look in Buffer now."
    )
    with pytest.raises(ConflictError, match="may be there already"):
        world.post()


def test_a_newer_version_does_not_change_what_was_approved(
    world: World, fake: FakeServices
) -> None:
    world.post()
    changed = _social("LinkedIn", "Instagram", "X", "Facebook", caption="Never seen by anybody.")
    campaign_data.edit(world.platform, world.campaign, "social", changed)
    assert world.sent().status is DELIVERED
    assert "Never seen" not in fake.posts[0]["asked"]["text"]
    with pytest.raises(ConflictError, match="Version 2 is not approved"):
        world.post(version=2)
    world.platform.launch.approve(ME, world.campaign, world.social, version=2)
    world.now += timedelta(minutes=1)
    world.post(version=2)  # a new version is a new post
    assert world.sent().status is DELIVERED
    assert "social-1-v2" in fake.posts[1]["asked"]["text"]


def test_the_day_is_read_again_before_a_post_leaves(world: World, fake: FakeServices) -> None:
    world.post(due_at=world.at(1))
    world.set_start(world.start + timedelta(days=30))
    failed = world.sent()
    assert (failed.status, failed.error) == (
        FAILED,
        "Not sent: This time is not on the day of the post.",
    )
    assert fake.posts == []


def test_another_user_sees_and_sends_nothing(world: World, fake: FakeServices) -> None:
    delivery = world.post()
    world.sent()
    asked = len(fake.asked)
    ids = (OTHER, world.campaign)
    calls: list[Callable[[], object]] = [
        lambda: world.service.post_offer(*ids, world.social, 1, 1),
        lambda: world.service.email_offer(*ids, world.email, 1, 1),
        lambda: world.post(scope=OTHER, after=delivery.id),
        lambda: world.mail(scope=OTHER),
        lambda: world.store.of_part(*ids, world.social, 1, Destination.BUFFER, 1),
        lambda: world.store.page(OTHER, limit=1, before=delivery.id),
        lambda: world.service.sent(*ids),
    ]
    for call in calls:
        with pytest.raises(NotFoundError):
            call()
    assert world.platform.deliveries(OTHER, limit=5) == ([], None)
    assert not world.store.departs(OTHER, delivery, until=world.now)
    assert len(fake.asked) == asked  # Buffer was not even asked


def test_a_deleted_campaign_takes_its_deliveries_along(world: World, fake: FakeServices) -> None:
    world.post()
    world.platform.manager.delete(ME, world.campaign)
    assert not world.service.send_next() and fake.posts == []


# --------------------------------------------------------------------------- #
# When it is sent again by itself, and when not
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("to", ["buffer", "brevo"])
def test_without_an_answer_a_person_has_to_look(
    world: World, fake: FakeServices, monkeypatch: pytest.MonkeyPatch, to: str
) -> None:
    send: Callable[..., Delivery] = world.post if to == "buffer" else world.mail
    made = fake.posts if to == "buffer" else fake.emails
    delivery = send()
    monkeypatch.setattr(outgoing, "_TIMEOUT_S", 0.2)
    fake.trouble.append(Trouble(delay_s=0.6))
    unknown = world.sent()
    monkeypatch.undo()
    name = to.capitalize()
    assert (unknown.status, unknown.next_attempt_at) == (UNKNOWN, None)
    assert unknown.error == (
        f"{name} did not answer in time. We do not know if it arrived. Look in {name} first."
    )
    assert len(made) == 1  # it did arrive

    world.now += timedelta(days=1)
    assert not world.restarted().send_next()  # not even after a restart
    with pytest.raises(ConflictError, match="may be there already"):
        send()
    send(after=delivery.id)  # the person has looked
    assert world.sent().status is DELIVERED and len(made) == 2
    entries, _ = world.platform.reviews.activity(ME, world.campaign, limit=2)
    assert entries[1].kind is ActivityKind.DELIVERY_UNKNOWN and entries[1].destination == to


@pytest.mark.parametrize(
    "trouble", [Trouble(cut=True), Trouble(503, "busy"), Trouble(200, refused("UNEXPECTED"))]
)
def test_an_error_after_the_request_left_is_not_tried_again(
    world: World, fake: FakeServices, trouble: Trouble
) -> None:
    world.post()
    fake.trouble.append(trouble)
    assert world.sent().status is UNKNOWN
    world.now += timedelta(hours=1)
    assert not world.service.send_next()


def test_a_limit_is_waited_for(world: World, fake: FakeServices) -> None:
    world.post()
    fake.trouble.append(Trouble(429, {"message": "Too many"}, {"Retry-After": "900"}))
    waiting = world.sent()
    assert (waiting.status, waiting.http_status) == (WAITING, 429)
    assert waiting.next_attempt_at == world.now + timedelta(minutes=15)
    assert waiting.error == "Buffer takes no more requests at the moment. Buffer says: Too many"
    with pytest.raises(ConflictError, match="is on its way there"):
        world.post()
    world.now += timedelta(minutes=15)
    assert world.sent().status is DELIVERED and len(fake.posts) == 1


def test_a_limit_for_longer_than_a_day_is_not_waited_for(world: World, fake: FakeServices) -> None:
    world.mail()
    fake.trouble.append(Trouble(429, {}, {"Retry-After": "90000"}))
    assert world.sent().status is FAILED
    world.now += timedelta(minutes=1)
    world.mail()  # nothing is there, so it can simply be sent again
    fake.trouble.append(Trouble(429, {}, {"Retry-After": "1"}))
    assert world.sent().next_attempt_at == world.now + RETRY_AFTER[0]  # our own pause at least


def test_without_a_connection_it_is_tried_again(world: World, fake: FakeServices) -> None:
    with fake_services() as gone:
        clients = Clients(brevo=gone.brevo())
    world.mail()
    nobody = world.restarted(clients)
    for pause in RETRY_AFTER:
        assert nobody.send_next()
        assert "No connection to Brevo" in world.last().error
        assert world.last().next_attempt_at == world.now + pause
        world.now += pause
    assert nobody.send_next() and world.last().status is FAILED
    assert world.last().attempts == len(RETRY_AFTER) + 1


def test_a_question_without_an_answer_may_be_asked_again(world: World, fake: FakeServices) -> None:
    """To ask for the channels makes nothing, so there is no doubt about the post."""
    world.post()
    world.now += timedelta(minutes=2)
    fake.asked_trouble.append(Trouble(500))
    assert world.sent().status is WAITING
    world.now += RETRY_AFTER[0]
    assert world.sent().status is DELIVERED and len(fake.posts) == 1


@pytest.mark.parametrize(
    ("trouble", "error"),
    [
        (
            Trouble(200, {"data": {"createPost": LIMIT_REACHED}}),
            "Buffer refused it. Buffer says: You have 10 scheduled posts",
        ),
        (Trouble(401, {}), "Buffer refused the key. It may have expired"),
    ],
)
def test_a_no_is_final_and_says_why(
    world: World, fake: FakeServices, trouble: Trouble, error: str
) -> None:
    world.post(due_at=world.at(1))
    fake.trouble.append(trouble)
    failed = world.sent()
    assert failed.status is FAILED and failed.error.startswith(error)
    past = world.choices()["li"].past
    assert past.there is None and past.failure == failed.error
    world.now += timedelta(minutes=1)
    draft = world.post()  # as a draft
    assert world.sent().status is DELIVERED
    past = world.choices()["li"].past
    assert past.there.id == draft.id and past.failure == ""

    # A second one that fails changes nothing about the first, which is still there.
    world.now += timedelta(minutes=1)
    world.post(after=draft.id)
    fake.trouble.append(trouble)
    assert world.sent().status is FAILED
    past = world.choices()["li"].past
    assert past.there.id == draft.id and past.failure.startswith(error)
    with pytest.raises(ConflictError, match="is there already"):
        world.post()


def test_a_channel_can_go_while_a_post_waits(world: World, fake: FakeServices) -> None:
    world.post()
    world.post("fb")
    world.now += timedelta(minutes=2)
    fake.channels[0]["isDisconnected"] = True
    del fake.channels[4]
    while world.service.send_next():
        pass
    errors = sorted(delivery.error for delivery in world.store.page(ME, limit=2))
    assert errors[0] == "Buffer does not have this channel any more."
    assert errors[1].startswith("Not sent: Buffer has lost the connection")
    assert fake.posts == []


def test_a_server_that_stops_in_the_middle_of_a_request(world: World, fake: FakeServices) -> None:
    world.post()
    claimed = world.store.claim(BOTH, at=world.now, until=world.now + timedelta(minutes=2))
    assert claimed is not None
    # It stopped before the request left: the next server sends it, once nobody else can.
    assert not world.restarted().send_next()
    world.now += timedelta(minutes=2)
    assert world.restarted().send_next()
    assert world.last().status is DELIVERED and len(fake.posts) == 1

    world.mail()
    claimed = world.store.claim(BOTH, at=world.now, until=world.now + timedelta(minutes=2))
    assert claimed is not None
    assert world.store.departs(*claimed, until=world.now + timedelta(minutes=2))
    # It stopped after that: nobody knows what became of it, and nothing is sent again.
    assert not world.restarted().send_next()
    assert world.last().status is WAITING  # the other server may still get its answer
    world.now += timedelta(minutes=2)
    assert not world.restarted().send_next()
    assert (world.last().status, world.last().error) == (
        UNKNOWN,
        "We do not know if it arrived. Look in Brevo first.",
    )
    assert fake.emails == []


@pytest.mark.parametrize(
    ("look", "logged"),
    [
        (1, "its result (failed) was not noted"),  # before Buffer is asked for its channels
        (2, "was not sent: its turn was over"),  # the last look, right before the request
    ],
)
def test_an_attempt_that_lost_its_turn_sends_nothing(
    world: World,
    fake: FakeServices,
    monkeypatch: pytest.MonkeyPatch,
    caplog: Any,
    look: int,
    logged: str,
) -> None:
    """The campaign is deleted in the middle of an attempt, after one of its two looks at it."""
    world.post()
    entry = PublishingService.entry
    looks: list[object] = []

    def and_delete(self: PublishingService, *args: Any) -> Any:
        found = entry(self, *args)
        looks.append(found)
        if len(looks) == look:
            world.platform.manager.delete(ME, world.campaign)
        return found

    monkeypatch.setattr(PublishingService, "entry", and_delete)
    assert world.service.send_next()
    assert fake.posts == [] and logged in caplog.text
    assert "delivered" not in caplog.text


def test_a_result_that_comes_too_late_changes_nothing(world: World, fake: FakeServices) -> None:
    """Two servers on one database. The first takes longer than its turn, the second sends."""
    world.post()
    turn = timedelta(minutes=2)
    slow = world.store.claim(BOTH, at=world.now, until=world.now + turn)
    world.now += turn
    quick = world.store.claim(BOTH, at=world.now, until=world.now + turn)
    assert slow is not None and quick is not None and quick[1].attempts == 2
    assert world.store.departs(*quick, until=world.now + turn)
    # The first one ends without a post. It can neither make the delivery fail, after which
    # a person would send a second post, nor make it due again while the request is on its way.
    for status, again in ((FAILED, None), (WAITING, world.now)):
        late = world.store.finish(
            *slow, status, http_status=None, error="late", next_attempt_at=again
        )
        assert not late and not world.restarted().send_next()
    assert (world.last().status, world.last().error) == (WAITING, "")
    assert world.store.finish(
        *quick, DELIVERED, http_status=200, error="", next_attempt_at=None, remote_id="post-1"
    )
    assert (world.last().status, world.last().remote_id) == (DELIVERED, "post-1")
    assert fake.posts == []


def test_what_waited_for_a_day_is_not_sent(world: World, fake: FakeServices) -> None:
    world.post()
    world.now += timedelta(hours=25)
    assert "more than a day" in world.sent().error and fake.posts == []


def test_the_sender_does_not_ask_who_else_uses_the_server(world: World, fake: FakeServices) -> None:
    """For the words of a service in an answer to a person, the database says who else uses the
    server. It can be locked just then. The sender stores the words without an address in any
    case, so a request that has left does not end in doubt because of that."""

    def locked() -> bool:
        raise StorageError("The database is locked.")

    world.service = world.restarted(Clients(fake.buffer(shows_addresses=locked)))
    world.post()
    fake.trouble.append(Trouble(429, {"message": "Too many requests from 192.0.2.17."}))
    waiting = world.sent()
    assert (waiting.status, fake.posts) == (WAITING, [])
    assert waiting.error.endswith("Buffer says: Too many requests from [address].")
    world.now += timedelta(minutes=3)
    fake.asked_trouble.append(Trouble(429, {"message": "Too many requests."}))
    with pytest.raises(StorageError):  # who asks in person is told
        world.choices()
    assert world.sent().status is DELIVERED and len(fake.posts) == 1


def test_the_log_has_no_key_and_no_words_of_a_service(
    world: World, fake: FakeServices, caplog: Any
) -> None:
    caplog.set_level(logging.DEBUG)
    world.post()
    fake.trouble.append(Trouble(400, {"message": f"Bad text: Cold water {BUFFER_KEY}"}))
    assert "Buffer says: Bad text: Cold water [REDACTED]" in world.sent().error
    assert "HTTP 400" in caplog.text
    for secret in (BUFFER_KEY, BREVO_KEY, "Cold water"):
        assert secret not in caplog.text and secret not in repr(vars(world.service))

    world.now += timedelta(minutes=1)
    world.service = world.restarted(Clients(brevo=fake.brevo(shows_addresses=lambda: True)))
    fake.asked_trouble.append(Trouble(401, NEW_ADDRESS))
    with pytest.raises(ServiceError, match=r"192\.0\.2\.17"):
        world.mail()
    world.mail()
    fake.trouble.append(Trouble(401, NEW_ADDRESS))
    assert "unrecognised IP address [address]. If you" in world.sent().error
    assert "Brevo does not know the address" in caplog.text and "192.0.2.17" not in caplog.text


# --------------------------------------------------------------------------- #
# In the background, and beside the webhook
# --------------------------------------------------------------------------- #
def _until(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


def test_the_server_sends_by_itself(world: World, fake: FakeServices) -> None:
    world.post()  # left by an earlier server
    world.service.start()
    _until(lambda: world.last().status is DELIVERED)
    world.now += timedelta(minutes=1)
    world.mail()
    _until(lambda: world.last().status is DELIVERED)
    world.service.close()
    assert (len(fake.posts), len(fake.emails)) == (1, 1)


def test_the_webhook_and_the_services_leave_each_other_alone(world: World) -> None:
    post = world.post()
    assert world.store.claim((Destination.WEBHOOK,), at=world.now, until=world.now) is None
    with pytest.raises(ConflictError, match="This went to Buffer"):
        world.platform.webhooks.repeat(ME, post.id)
    assert world.platform.webhooks.page(ME, limit=5) == ([], None)
    world.service.send_next()
    world.now += timedelta(minutes=1)
    ids = (ME, world.campaign, world.social)
    world.store.add(*ids, 1, campaign_name="S", title="T", at=world.now)
    assert not world.service.send_next()
    listed, _ = world.platform.deliveries(ME, limit=5)
    assert [d.destination for d in listed] == [Destination.WEBHOOK, Destination.BUFFER]
    assert [d.id for d in world.service.sent(ME, world.campaign)] == [post.id]


def test_a_service_without_a_key_is_not_connected(world: World, fake: FakeServices) -> None:
    only_buffer = world.restarted(Clients(buffer=fake.buffer()))
    assert only_buffer.connection(Destination.BUFFER).connected
    assert not only_buffer.connection(Destination.BREVO).connected
    with pytest.raises(ConflictError, match="Brevo is not connected"):
        only_buffer.email_offer(ME, world.campaign, world.email, 1, 1)
    world.mail()
    assert not only_buffer.send_next()  # it waits for a server that can send it

    off = world.restarted(Clients())
    off.start()
    assert not off.send_next() and off._queue._thread is None
    off.close()


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.mark.parametrize("empty", [None, "", "  "])
def test_an_empty_key_is_no_key(empty: str | None) -> None:
    settings = _settings(buffer_api_key=empty, brevo_api_key=empty)
    clients = Clients.configured(settings, alone=lambda: True)
    assert clients == Clients(None, None, ())


def test_only_who_has_a_server_alone_sees_its_address() -> None:
    settings = _settings(buffer_api_key=BUFFER_KEY, brevo_api_key=BREVO_KEY)
    alone = [True]
    clients = Clients.configured(settings, alone=lambda: alone[0])
    for alone[0] in (True, False):  # somebody else can come while the server runs
        for client in (clients.buffer, clients.brevo):
            assert client is not None
            said = client._service.says({"message": "192.0.2.17 is new here."})
            assert ("192.0.2.17" in said) is alone[0]


def test_what_is_stored_of_the_words_of_a_service_never_has_an_address(
    world: World, fake: FakeServices
) -> None:
    """An answer is for who asks now. The list of deliveries and the history are read later, when
    somebody else may use the server too."""
    alone = {"shows_addresses": lambda: True}
    world.service = world.restarted(Clients(fake.buffer(**alone), fake.brevo(**alone)))
    refusal = Trouble(403, {"message": "192.0.2.17 and 2001:db8::17 are new here."})
    fake.asked_trouble.append(refusal)
    with pytest.raises(ServiceError, match=r"says: 192\.0\.2\.17 and 2001:db8::17 are new here"):
        world.choices()

    def stored() -> list[str]:
        """What one attempt leaves of them in the list of deliveries and in the history."""
        error = world.sent().error
        entries, _ = world.platform.reviews.activity(ME, world.campaign, limit=1)
        return [text.split(" says: ")[1] for text in (error, str(entries[0].note))]

    for send in (world.post, world.mail):  # the request that makes something is refused
        send()
        fake.trouble.append(refusal)
        assert stored() == ["[address] and [address] are new here."] * 2
        world.now += timedelta(minutes=1)
    world.post()
    world.now += timedelta(minutes=3)  # the sender has to ask for the channels again
    fake.asked_trouble.append(refusal)
    assert stored() == ["[address] and [address] are new here."] * 2
    assert world.last().status is FAILED and fake.posts == fake.emails == []


def test_a_key_that_cannot_be_one_turns_it_off(world: World, caplog: Any) -> None:
    values = {"buffer_api_key": "two words", "brevo_api_key": "k\u00e9y"}
    service = world.restarted(Clients.configured(_settings(**values), alone=lambda: True))
    for destination, setting in zip(BOTH, ("CF_BUFFER_API_KEY", "CF_BREVO_API_KEY"), strict=True):
        connection = service.connection(destination)
        assert not connection.connected and str(connection.problem).startswith(setting)
    assert "two words" not in caplog.text and "Buffer is off" in caplog.text
    with pytest.raises(ConflictError, match="CF_BUFFER_API_KEY has a character"):
        service.post_offer(ME, world.campaign, world.social, 1, 1)


def test_a_service_that_does_not_answer_a_question(world: World, fake: FakeServices) -> None:
    fake.asked_trouble.append(Trouble(500))
    with pytest.raises(InDoubtError, match="HTTP 500"):
        world.choices()
    fake.keys["brevo"] = "another"
    with pytest.raises(ServiceError, match="Brevo says: Key not found"):
        world.service.email_offer(ME, world.campaign, world.email, 1, 1)
    assert len(world.choices()) == 6  # no error is remembered


# --------------------------------------------------------------------------- #
# What is stored
# --------------------------------------------------------------------------- #
def test_the_deliveries_of_an_older_database_are_those_of_the_webhook(tmp_path: Path) -> None:
    path = tmp_path / "campaign_forge.db"
    earlier = tuple(migration for migration in MIGRATIONS if migration.number < 9)
    moment = "2026-12-29T10:00:00.000000+00:00"
    with closing(Database(path, migrations=earlier)) as database, database.write() as conn:
        conn.execute(
            "INSERT INTO campaigns (id, org_id, user_id, name, workflow, status, brief_json, "
            "skip_steps_json, revision, created_at, updated_at) "
            "VALUES ('cmp-1', ?, ?, 'Summer', 'email-sequence', 'draft', '{}', '[]', 1, ?, ?)",
            (ME.org_id, ME.user_id, moment, moment),
        )
        for number, status in enumerate(("delivered", "failed", "waiting"), 1):
            row = {
                "id": f"msg_{number}",
                "org_id": ME.org_id,
                "user_id": ME.user_id,
                "campaign_id": "cmp-1",
                "item_id": "item-1",
                "number": number,
                "campaign_name": "Summer",
                "title": "Core copy",
                "status": status,
                "attempts": 1,
                "error": "The receiver answered HTTP 503." if status == "failed" else "",
                "created_at": moment,
                "queued_at": moment,
                "next_attempt_at": moment if status == "waiting" else None,
            }
            conn.execute(
                f"INSERT INTO webhook_deliveries ({', '.join(row)}) "
                f"VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )
    with closing(Database(path)) as database:
        store = DeliveryStore(database)
        found = store.page(ME, limit=9)
        assert [(d.version, d.status) for d in found] == [(3, WAITING), (2, FAILED), (1, DELIVERED)]
        for delivery in found:
            assert delivery.destination is Destination.WEBHOOK
            assert (delivery.part, delivery.mode, delivery.remote_id) == (None, None, None)
        assert store.parts_of(ME, "cmp-1") == []
        now = datetime(2026, 12, 29, 11, tzinfo=timezone.utc)
        assert store.claim(BOTH, at=now, until=now) is None
        claimed = store.claim((Destination.WEBHOOK,), at=now, until=now)
        assert claimed is not None and claimed[1].id == "msg_3"  # it still goes out


def test_a_restored_backup_sends_nothing_a_second_time(world: World, tmp_path: Path) -> None:
    world.post()
    later = world.now + timedelta(minutes=1)
    world.store.add(ME, world.campaign, world.social, 1, campaign_name="S", title="T", at=later)
    snapshot(tmp_path / "memory.db", tmp_path / "copy.db", lambda text: text)
    with closing(Database(tmp_path / "copy.db")) as copy:
        store = DeliveryStore(copy)
        to_webhook, to_buffer = store.page(ME, limit=9)
        assert (to_buffer.status, to_buffer.error) == (UNKNOWN, Destination.BUFFER.in_doubt)
        assert to_webhook.status is WAITING  # a receiver knows the repeat by its id
        assert store.claim(BOTH, at=world.now + timedelta(days=1), until=world.now) is None
    assert world.service.send_next()  # the original goes on
    assert world.service.sent(ME, world.campaign)[0].status is DELIVERED


def test_the_log_of_the_webhook_does_not_push_out_what_is_in_buffer(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deliveries, "MAX_DELIVERIES_PER_SCOPE", 2)
    world.post()
    world.sent()
    ids = (ME, world.campaign, world.social)
    for number in range(4):
        at = world.now + timedelta(minutes=number)
        added = world.store.add(*ids, 1, campaign_name="S", title="T", at=at)
        world.store.finish(ME, added, DELIVERED, http_status=200, error="", next_attempt_at=None)
    assert len(world.store.page(ME, limit=9, destination=Destination.WEBHOOK)) == 2
    assert len(world.service.sent(ME, world.campaign)) == 1


def test_a_full_log_keeps_what_says_that_something_is_there(
    world: World, fake: FakeServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deliveries, "MAX_DELIVERIES_PER_SCOPE", 3)

    def sent(send: Callable[[], object]) -> Delivery:
        world.now += timedelta(seconds=1)
        send()
        return world.sent()

    assert sent(lambda: world.post("fb", 4)).status is DELIVERED  # the oldest of all
    fake.trouble.append(Trouble(200, {"data": {"createPost": LIMIT_REACHED}}))
    assert sent(lambda: world.post("x", 3)).status is FAILED
    first = sent(world.post)
    assert first.status is DELIVERED
    # The log is full. A failed try goes before anything that is there.
    assert sent(world.mail).status is DELIVERED
    with pytest.raises(ConflictError, match="is there already"):
        world.post("fb", 4)
    # And so does a row that a later one for the same post in the same channel replaced.
    monkeypatch.setattr(deliveries, "MAX_DELIVERIES_PER_SCOPE", 4)
    assert sent(lambda: world.post(after=first.id)).status is DELIVERED
    assert sent(lambda: world.post("x", 3)).status is DELIVERED
    kept = world.store.page(ME, limit=9)
    assert len(kept) == 4 and first.id not in [delivery.id for delivery in kept]
    for again in (lambda: world.post("fb", 4), world.post, world.mail):
        with pytest.raises(ConflictError, match="is there already"):
            again()


# --------------------------------------------------------------------------- #
# Over HTTP
# --------------------------------------------------------------------------- #
def test_the_endpoints(tmp_path: Path, fake: FakeServices) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from campaign_forge.api import create_app
    from campaign_forge.api.gate import scope_for

    mine, theirs = {"X-API-Key": "key-mine-0123456789"}, {"X-API-Key": "key-theirs-0123456789"}
    settings = _settings(
        provider="fake",
        memory_db=tmp_path / "memory.db",
        runs_dir=tmp_path / "runs",
        api_keys=f"{mine['X-API-Key']},{theirs['X-API-Key']}",
    )
    platform = Platform(settings, clients=fake.clients())
    scope = scope_for(mine["X-API-Key"])
    social_texts = _social("LinkedIn", "LinkedIn", "LinkedIn")
    campaign = campaign_data.campaign(platform, scope=scope, social=social_texts)
    start = datetime.now(timezone.utc).date() + timedelta(days=3)
    platform.campaigns.update(scope, campaign, revision=1, dates=CampaignDates(start=start))
    social, email = (
        campaign_data.item_id(platform, campaign, name, scope) for name in ("social", "email")
    )
    for item in (social, email):
        platform.launch.approve(scope, campaign, item, version=1)

    with TestClient(create_app(settings, platform=platform)) as client:

        def ask(method: str, path: str, headers: Any = mine, **body: Any) -> Any:
            return client.request(method, f"/api/v2{path}", headers=headers, json=body or None)

        assert ask("GET", "/connectors").json() == {
            "buffer": {"connected": True, "problem": None},
            "brevo": {"connected": True, "problem": None},
        }
        assert ask("GET", "/connectors", headers={}).status_code == 401
        assert fake.asked == []
        texts = f"/campaigns/{campaign}/content"
        post, mail = f"{texts}/{social}/parts/1/buffer", f"{texts}/{email}/parts/2/brevo"
        listing = f"/campaigns/{campaign}/deliveries"

        offer = ask("GET", f"{post}?version=1").json()
        first = offer["channels"][0]
        assert (offer["platform"], offer["link"]) == ("LinkedIn", "")
        assert offer["date"] == start.isoformat()
        assert (first["id"], first["network"], first["fits"]) == ("li", "LinkedIn", True)
        assert (first["timezone"], first["limit"], first["there"]) == ("Europe/Rome", 3000, None)
        due = f"{start.isoformat()}T09:00:00+01:00"
        queued = ask("POST", post, version=1, channel_id="li", due_at=due)
        assert queued.status_code == 202, queued.text
        delivery = queued.json()
        assert (delivery["destination"], delivery["mode"]) == ("buffer", "scheduled")
        assert (delivery["part"], delivery["target_name"]) == (1, "EcoSip on LinkedIn")
        assert "target" not in delivery
        again = ask("POST", post, version=1, channel_id="li")
        assert again.status_code == 409 and "Nothing was sent a second time" in again.text
        _until(lambda: ask("GET", listing).json()[0]["status"] != "waiting")
        (there,) = ask("GET", listing).json()
        assert (there["status"], there["remote_id"]) == ("delivered", "post-1")
        assert fake.posts[0]["dueAt"] == f"{start.isoformat()}T08:00:00.000Z"
        seen = ask("GET", f"{post}?version=1").json()["channels"][0]["there"]
        assert seen["id"] == delivery["id"]
        second = ask("POST", post, version=1, channel_id="li", after=delivery["id"])
        assert second.status_code == 202 and second.json()["mode"] == "draft"

        offer = ask("GET", f"{mail}?version=1").json()
        assert offer["subject"] == "Letter 2"
        assert offer["senders"] == [{"id": 7, "name": "EcoSip", "email": "hello@ecosip.example"}]
        made = ask("POST", mail, version=1, sender_id=7)
        assert (made.status_code, made.json()["mode"]) == (202, "draft")
        _until(lambda: len(fake.emails) == 1 and len(fake.posts) == 2)

        # What cannot be: no time zone, a wrong field, a version that is not there.
        naive = f"{start.isoformat()}T09:00:00"
        assert ask("POST", post, version=1, channel_id="li", due_at=naive).status_code == 422
        assert ask("POST", mail, version=1, sender_id=7, send_now=True).status_code == 422
        assert ask("GET", f"{post}?version=2").status_code == 404
        # Nobody else gets there.
        calls: list[tuple[str, str, dict[str, Any]]] = [
            ("GET", f"{post}?version=1", {}),
            ("GET", f"{mail}?version=1", {}),
            ("POST", post, {"version": 1, "channel_id": "li"}),
            ("POST", mail, {"version": 1, "sender_id": 7}),
        ]
        for method, path, body in calls:
            assert ask(method, path, headers=theirs, **body).status_code == 404
        assert ask("GET", listing, headers=theirs).status_code == 404
        assert ask("GET", "/deliveries", headers=theirs).json()["items"] == []

        listed = ask("GET", "/deliveries?limit=2").json()
        assert [d["destination"] for d in listed["items"]] == ["brevo", "buffer"]
        following = ask("GET", f"/deliveries?before={listed['next_before']}").json()
        assert [d["id"] for d in following["items"]] == [delivery["id"]]
        assert ask("GET", "/webhook/deliveries").json()["items"] == []
        repeated = ask("POST", f"/webhook/deliveries/{delivery['id']}/repeat")
        assert repeated.status_code == 409

        assert platform.connectors._senders is not None
        platform.connectors._senders._until = None
        fake.asked_trouble.append(Trouble(401, NEW_ADDRESS))
        failed = ask("GET", f"{mail}?version=1")
        assert (failed.status_code, failed.json()["error"]["type"]) == (502, "service_error")
        assert "Authorized IPs" in failed.text and "192.0.2.17" not in failed.text
