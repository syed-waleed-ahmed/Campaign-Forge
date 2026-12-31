"""The clients for Buffer and Brevo against a fake server: what they send, and what they make
of every kind of answer."""

from __future__ import annotations

import socket
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from campaign_forge.exceptions import ConfigurationError, ServiceError
from campaign_forge.tools import buffer, outgoing
from campaign_forge.tools.brevo import BREVO, BrevoClient, NewEmail
from campaign_forge.tools.buffer import (
    BUFFER,
    BufferChannel,
    BufferClient,
    BufferPost,
    MissingPostsError,
    NewPost,
)
from campaign_forge.tools.outgoing import InDoubtError, NotSentError, RefusedError
from tests.fake_services import (
    BREVO_KEY,
    BUFFER_KEY,
    MAY_ASK,
    NEW_ADDRESS,
    FakeServices,
    Trouble,
    asked_for,
    fake_services,
    refused,
)

SOON = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)
EMAIL = NewEmail(name="Summer: Hi", subject="Hi", html="<p>Hello there</p>", sender_id=7)


@pytest.fixture
def fake() -> Iterator[FakeServices]:
    with fake_services() as services:
        yield services


def _channel(fake: FakeServices, name: str) -> BufferChannel:
    return next(channel for channel in fake.buffer().channels() if channel.id == name)


def _post(fake: FakeServices, name: str = "li", **values: Any) -> dict[str, Any]:
    """What Buffer was asked for."""
    fake.buffer().create_post(NewPost(_channel(fake, name), "Cold water", **values))
    asked: dict[str, Any] = fake.posts[-1]["asked"]
    return asked


# --------------------------------------------------------------------------- #
# What they send and read
# --------------------------------------------------------------------------- #
def test_the_channels_of_every_organization(fake: FakeServices) -> None:
    channels = {channel.id: channel for channel in fake.buffer().channels()}
    assert list(channels) == ["li", "ig", "me", "x", "fb", "group"]
    assert (channels["li"].title, channels["x"].title) == ("EcoSip", "ecosip")
    assert channels["li"].timezone == "Europe/Rome"
    assert [name for name, channel in channels.items() if channel.by_hand] == ["me", "group"]
    fake.channels.clear()
    assert fake.buffer().channels() == ()


def test_a_post_is_a_draft_or_has_a_time_and_is_never_published_at_once(
    fake: FakeServices,
) -> None:
    draft = _post(fake)
    assert draft == {
        "channelId": "li",
        "text": "Cold water",
        "schedulingType": "automatic",
        "mode": "addToQueue",
        "saveToDraft": True,
    }
    planned = _post(fake, due_at=SOON.astimezone(timezone(timedelta(hours=2))))
    assert planned["mode"] == "customScheduled" and "saveToDraft" not in planned
    assert planned["dueAt"] == f"{SOON:%Y-%m-%dT%H:%M:%S}.000Z"
    assert [post["status"] for post in fake.posts] == ["draft", "scheduled"]


def test_some_networks_need_a_kind_and_some_channels_a_person(fake: FakeServices) -> None:
    assert _post(fake, "fb")["metadata"] == {"facebook": {"type": "post"}}
    instagram = _post(fake, "me")
    assert instagram["metadata"] == {"instagram": {"type": "post", "shouldShareToFeed": True}}
    assert instagram["schedulingType"] == "notification"
    assert _post(fake, "group")["schedulingType"] == "notification"


def test_a_post_with_its_numbers(fake: FakeServices) -> None:
    _post(fake)
    _post(fake, due_at=SOON)
    # Buffer gives a post that is not out every number as 0. Nobody counted that.
    assert {number["value"] for post in fake.posts for number in post["metrics"]} == {0}
    for name, status in (("post-1", "draft"), ("post-2", "scheduled")):
        post = fake.buffer().post(name)
        assert (post.status, post.sent_at, post.metrics) == (status, None, None)
    fake.posts[0] |= {
        "status": "sent",
        "sentAt": "2026-12-30T08:00:00.000Z",
        "externalLink": "https://linkedin.example/1",
        "metricsUpdatedAt": "2026-12-31T08:00:00.000Z",
        "metrics": [
            {"type": "clicks", "name": "Clicks", "value": 12, "unit": "count"},
            {"type": "engagementRate", "name": "Rate", "value": 3.5, "unit": "percentage"},
        ],
    }
    post = fake.buffer().post("post-1")
    assert post.sent_at == datetime(2026, 12, 30, 8, tzinfo=timezone.utc)
    assert post.external_link == "https://linkedin.example/1"
    assert [(m.type, m.value, m.unit) for m in post.metrics or ()] == [
        ("clicks", 12.0, "count"),
        ("engagementRate", 3.5, "percentage"),
    ]
    with pytest.raises(RefusedError, match="Buffer says: Post not found"):
        fake.buffer().post("post-9")


def test_many_posts_are_read_with_one_request(fake: FakeServices) -> None:
    for _ in range(3):
        _post(fake)
    fake.posts[1] |= {
        "status": "sent",
        "sentAt": "2026-12-30T08:00:00.000Z",
        "metrics": [{"type": "clicks", "name": "Clicks", "value": 12, "unit": "count"}],
    }
    fake.asked.clear()
    posts = fake.buffer().posts(["post-3", "post-2", "post-1"])
    assert fake.asked == ["p0 post p1 post p2 post"]
    assert {post_id: post.status for post_id, post in posts.items()} == {
        "post-3": "draft",
        "post-2": "sent",
        "post-1": "draft",
    }
    assert posts["post-2"].metrics is not None and posts["post-1"].metrics is None
    assert posts["post-2"].service == "linkedin"
    assert fake.buffer().posts([]) == {} and len(fake.asked) == 1  # nothing to ask
    with pytest.raises(ValueError, match="30"):
        fake.buffer().posts([f"post-{number}" for number in range(31)])


def test_a_missing_post_is_named_and_empties_the_whole_answer(fake: FakeServices) -> None:
    for _ in range(3):
        _post(fake)
    with pytest.raises(MissingPostsError, match="Buffer says: Post not found") as missing:
        fake.buffer().posts(["post-1", "post-8", "post-2", "post-9"])
    assert (missing.value.gone, missing.value.hidden) == ({"post-8"}, set())
    fake.hidden.add("post-2")
    with pytest.raises(MissingPostsError) as missing:
        fake.buffer().posts(["post-1", "post-2"])
    assert (missing.value.gone, missing.value.hidden) == (set(), {"post-2"})


@pytest.mark.parametrize(
    ("errors", "error", "says"),
    [
        # Nobody says which post it is about.
        ([("NOT_FOUND", None)], RefusedError, "refused it. Buffer says: No"),
        ([("NOT_FOUND", ["p7"])], RefusedError, "refused it"),
        ([("NOT_FOUND", [["p0"]])], RefusedError, "refused it"),
        # It is about a part of a post. Without this one, the numbers would only seem to be missing.
        ([("FORBIDDEN", ["p0", "metrics"])], RefusedError, "insights:read"),
        ([("UNEXPECTED", ["p0", "metrics"])], InDoubtError, "an error. Buffer says: No"),
        # A post is missing, and something else is wrong too.
        ([("NOT_FOUND", ["p0"]), ("UNEXPECTED", ["p1"])], InDoubtError, "an error"),
        ([("RATE_LIMIT_EXCEEDED", ["p0"])], NotSentError, "no more requests"),
        ([("UNAUTHORIZED", None)], RefusedError, "It may have expired"),
    ],
)
def test_a_part_of_an_answer_about_posts_is_none(
    fake: FakeServices, errors: list[tuple[str, Any]], error: type[ServiceError], says: str
) -> None:
    """The numbers of a post can be empty for two reasons: there are none, or they failed. Only
    the errors beside the answer tell the two apart."""
    answer = {
        "data": {"p0": {"id": "post-1", "status": "sent", "metrics": None}},
        "errors": [
            {"message": "No", "path": path, "extensions": {"code": code}} for code, path in errors
        ],
    }
    fake.asked_trouble.append(Trouble(200, answer))
    with pytest.raises(error, match=says) as raised:
        fake.buffer().posts(["post-1", "post-2"])
    assert not isinstance(raised.value, MissingPostsError)


@pytest.mark.parametrize(
    "data",
    [
        None,
        {"p0": {"id": "post-1", "status": "sent"}},
        {"p0": {"id": "post-2"}, "p1": {"id": "post-1"}},
        {"p0": {"id": "post-1"}, "p1": None},
    ],
)
def test_an_answer_that_is_not_about_the_posts_that_were_asked_for(
    fake: FakeServices, data: Any
) -> None:
    fake.asked_trouble.append(Trouble(200, {"data": data}))
    with pytest.raises(InDoubtError, match="cannot read") as raised:
        fake.buffer().posts(["post-1", "post-2"])
    assert raised.value.unreadable
    fake.asked_trouble.append(Trouble(503, "busy"))
    with pytest.raises(InDoubtError, match="HTTP 503") as raised:
        fake.buffer().posts(["post-1", "post-2"])
    assert not raised.value.unreadable


def test_the_fake_judges_a_document_by_what_it_asks_for() -> None:
    """Not by the name that the client gave it, which could say anything."""
    posts = buffer._posts_document(["p0", "p1"])
    documents = (buffer._ORGANIZATIONS, buffer._CHANNELS, posts, buffer._CREATE_POST)
    asked = [asked_for(document) for document in documents]
    assert asked == ["account", "channels", "p0 post p1 post", "mutation createPost"]
    assert all(MAY_ASK.fullmatch(fields) for fields in asked)
    for document, fields in (
        ("mutation CreatePost { deletePost(input: {id: 1}) { id } }", "mutation deletePost"),
        ("mutation Post($i: I!) { publishPostNow(input: $i) { id } }", "mutation publishPostNow"),
        ("query Post { post(input: {id: 1}) { id } channels { id } }", "post channels"),
        ("query Post { mine: post(input: {id: 1}) { id } }", "mine post"),
        ("query P { p0: post(input: 1) { id } channels { id } }", "p0 post channels"),
        ("mutation P { p0: post(input: 1) { id } }", "mutation p0 post"),
        ("{ account { id } }", "nothing that can be read"),
    ):
        assert asked_for(document) == fields and not MAY_ASK.fullmatch(fields)
    # Such a request is refused, and the test around it does not end well.
    with pytest.raises(AssertionError), fake_services() as fake, pytest.raises(ServiceError):
        fake.buffer()._ask("deletePost", "mutation CreatePost { deletePost { id } }")
    assert fake.asked == ["mutation deletePost"] and fake.posts == []


def test_an_email_is_always_a_draft(fake: FakeServices) -> None:
    made = fake.brevo().create_draft(EMAIL.model_copy(update={"preview_text": "Look"}))
    assert made == 11
    assert fake.emails[0]["asked"] == {
        "name": "Summer: Hi",
        "sender": {"id": 7},
        "subject": "Hi",
        "htmlContent": "<p>Hello there</p>",
        "previewText": "Look",
    }
    assert "previewText" not in _asked_email(fake)
    assert [(s.id, s.active) for s in fake.brevo().senders()] == [(7, True), (8, False)]
    fake.senders.clear()
    assert fake.brevo().senders() == ()


def test_the_client_for_brevo_reads_and_makes_drafts_and_nothing_else(fake: FakeServices) -> None:
    """Its key could also send and delete campaigns."""
    client = fake.brevo()
    client.create_draft(EMAIL)
    client.senders()
    client.campaign(11)
    assert fake.asked == ["POST /emailCampaigns", "GET /senders", "GET /emailCampaigns/11"]
    assert type(client.hiding_addresses()) is BrevoClient and len(fake.asked) == 3  # no request
    able = {name for name in vars(BrevoClient) if not name.startswith("_")}
    # A new one belongs into this test.
    assert able == {"create_draft", "senders", "campaign", "hiding_addresses"}


def _asked_email(fake: FakeServices) -> dict[str, Any]:
    fake.brevo().create_draft(EMAIL)
    asked: dict[str, Any] = fake.emails[-1]["asked"]
    return asked


def test_an_email_campaign_with_its_numbers(fake: FakeServices) -> None:
    fake.brevo().create_draft(EMAIL)
    draft = fake.brevo().campaign(11)
    assert (draft.status, draft.sent_at, draft.stats) == ("draft", None, None)
    fake.emails[0] |= {
        "status": "sent",
        "sentDate": "2026-12-30T10:00:00+01:00",
        "statistics": {"globalStats": {"sent": 100, "delivered": 98, "uniqueClicks": 9}},
    }
    sent = fake.brevo().campaign(11)
    assert sent.sent_at == datetime(2026, 12, 30, 9, tzinfo=timezone.utc)
    assert sent.stats is not None
    assert (sent.stats.sent, sent.stats.unique_clicks, sent.stats.viewed) == (100, 9, None)
    with pytest.raises(RefusedError, match="does not exist"):
        fake.brevo().campaign(12)


# --------------------------------------------------------------------------- #
# What an error says about whether something was made
# --------------------------------------------------------------------------- #
def _create(fake: FakeServices) -> dict[str, Callable[[], object]]:
    channel = _channel(fake, "li")
    return {
        "buffer": lambda: fake.buffer().create_post(NewPost(channel, "Cold")),
        "brevo": lambda: fake.brevo().create_draft(EMAIL),
    }


@pytest.mark.parametrize(
    ("to", "trouble", "error", "says"),
    [
        # Nothing was made, and later it may work.
        ("buffer", Trouble(429, {}, {"Retry-After": "60"}), NotSentError, "no more requests"),
        ("brevo", Trouble(429, {}, {"x-sib-ratelimit-reset": "60"}), NotSentError, "no more"),
        (
            "buffer",
            Trouble(200, refused("RATE_LIMIT_EXCEEDED", retryAfterSeconds=60)),
            NotSentError,
            "no more requests",
        ),
        # Nothing was made, and it would fail again.
        ("buffer", Trouble(401, {}), RefusedError, "It may have expired"),
        ("buffer", Trouble(200, refused("UNAUTHORIZED")), RefusedError, "It may have expired"),
        ("buffer", Trouble(200, refused("FORBIDDEN")), RefusedError, "posts:write"),
        ("buffer", Trouble(403, {}), RefusedError, "posts:write"),
        ("buffer", Trouble(400, {}), RefusedError, "HTTP 400"),
        ("brevo", Trouble(401, {"message": "Bad"}), RefusedError, r"expired.*\(All\).*says: Bad$"),
        ("brevo", Trouble(403, {"message": "Bad"}), RefusedError, r"expired.*\(All\).*says: Bad$"),
        ("brevo", Trouble(402, {"message": "No credits"}), RefusedError, "says: No credits"),
        # Nobody knows.
        ("buffer", Trouble(500, "<html>"), InDoubtError, "HTTP 500"),
        ("brevo", Trouble(502, None), InDoubtError, "HTTP 502"),
        ("brevo", Trouble(408, None), InDoubtError, "HTTP 408"),
        ("brevo", Trouble(302, None, {"Location": "/x"}), InDoubtError, "HTTP 302"),
        ("buffer", Trouble(200, refused("UNEXPECTED")), InDoubtError, "says: No."),
        ("buffer", Trouble(200, {"errors": [{"message": "?"}]}), InDoubtError, "says: ?"),
        ("buffer", Trouble(200, "not JSON"), InDoubtError, "cannot read"),
        ("buffer", Trouble(200, {"data": {"createPost": {}}}), InDoubtError, "an error"),
        ("brevo", Trouble(201, {"id": "eleven"}), InDoubtError, "cannot read"),
        ("buffer", Trouble(cut=True), InDoubtError, "The connection to Buffer broke"),
        ("brevo", Trouble(cut=True), InDoubtError, "The connection to Brevo broke"),
    ],
)
def test_an_error_says_whether_it_may_be_sent_again(
    fake: FakeServices, to: str, trouble: Trouble, error: type[ServiceError], says: str
) -> None:
    create = _create(fake)[to]
    fake.trouble.append(trouble)
    with pytest.raises(error, match=says) as raised:
        create()
    assert type(raised.value) is error
    if isinstance(raised.value, NotSentError):
        assert raised.value.pause_s == 60


@pytest.mark.parametrize(
    ("kind", "error"),
    [
        ("LimitReachedError", RefusedError),
        ("InvalidInputError", RefusedError),
        ("NotFoundError", RefusedError),
        ("UnauthorizedError", RefusedError),
        ("UnexpectedError", InDoubtError),
        ("RestProxyError", InDoubtError),
        ("SomethingNewError", InDoubtError),
    ],
)
def test_the_kinds_of_errors_of_a_post(
    fake: FakeServices, kind: str, error: type[ServiceError]
) -> None:
    create = _create(fake)["buffer"]
    answer = {"__typename": kind, "message": "Your plan has\n10 posts"}
    fake.trouble.append(Trouble(200, {"data": {"createPost": answer}}))
    with pytest.raises(error, match="Buffer says: Your plan has 10 posts"):
        create()


def test_a_post_that_was_made_counts_although_a_part_of_the_answer_failed(
    fake: FakeServices,
) -> None:
    create = _create(fake)["buffer"]
    made = {"__typename": "PostActionSuccess", "post": {"id": "p", "externalLink": None}}
    answer = {"data": {"createPost": made}, **refused("UNEXPECTED", "no link")}
    fake.trouble.append(Trouble(200, answer))
    assert create().id == "p"  # type: ignore[attr-defined]


def test_no_answer_in_time(fake: FakeServices, monkeypatch: pytest.MonkeyPatch) -> None:
    create = _create(fake)["buffer"]
    monkeypatch.setattr(outgoing, "_TIMEOUT_S", 0.2)
    fake.trouble.append(Trouble(delay_s=0.6))
    with pytest.raises(InDoubtError, match="did not answer in time"):
        create()
    assert len(fake.posts) == 1  # and it was made all the same


def test_an_answer_without_an_end(fake: FakeServices, monkeypatch: pytest.MonkeyPatch) -> None:
    create = _create(fake)["brevo"]
    monkeypatch.setattr(outgoing, "_MAX_ANSWER_BYTES", 5)
    with pytest.raises(InDoubtError, match="did not answer in time"):
        create()


def test_without_a_connection_nothing_was_made() -> None:
    with fake_services() as gone:
        client = gone.brevo()
    with pytest.raises(NotSentError, match=r"No connection to Brevo \(Connect"):
        client.create_draft(EMAIL)

    def fails(host: str, port: int) -> list[str]:
        raise socket.gaierror("no such host")

    with pytest.raises(NotSentError, match="Brevo was not found"):
        BrevoClient(BREVO_KEY, _with(BREVO, resolver=fails)).senders()


def _with(service: Any, **changes: Any) -> Any:
    from dataclasses import replace

    return replace(service, **changes)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"])
def test_the_real_address_never_leads_into_the_private_network(address: str) -> None:
    here = _with(BUFFER, resolver=lambda host, port: [address])
    with pytest.raises(RefusedError, match="private network"):
        BufferClient(BUFFER_KEY, here).channels()


# --------------------------------------------------------------------------- #
# The key
# --------------------------------------------------------------------------- #
def test_the_addresses_are_fixed_and_encrypted() -> None:
    assert (BUFFER.url, BREVO.url) == ("https://api.buffer.com", "https://api.brevo.com/v3")
    assert BUFFER.private_hosts == BREVO.private_hosts == frozenset()


def test_a_wrong_key_is_named_and_not_shown(fake: FakeServices) -> None:
    with pytest.raises(RefusedError, match="CF_BUFFER_API_KEY.*Buffer says: Not authorized"):
        fake.buffer("buffer-another-key").channels()
    with pytest.raises(RefusedError, match="CF_BREVO_API_KEY.*Brevo says: Key not found"):
        fake.brevo("brevo-another-key").senders()
    fake.asked_trouble.append(Trouble(401, {"message": f"The key {BREVO_KEY} is not known"}))
    with pytest.raises(RefusedError) as raised:
        fake.brevo().senders()
    assert BREVO_KEY not in str(raised.value) and "[REDACTED] is not known" in str(raised.value)
    assert BREVO_KEY not in repr(fake.brevo()._service)
    assert BUFFER_KEY not in repr(fake.buffer()._service)


def test_an_address_that_brevo_does_not_know_is_not_the_fault_of_the_key(
    fake: FakeServices,
) -> None:
    fake.asked_trouble += [Trouble(401, NEW_ADDRESS)] * 2 + [Trouble(403, NEW_ADDRESS)]
    with pytest.raises(RefusedError) as raised:
        fake.brevo(shows_addresses=lambda: True).senders()
    assert raised.value.message.startswith("Brevo does not know the address of this server yet.")
    assert "https://app.brevo.com/security/authorised_ips" in raised.value.message
    assert "expired" not in str(raised.value) and "192.0.2.17" in raised.value.said
    assert "192.0.2.17" not in raised.value.message
    # Another user of the same server does not learn its address.
    with pytest.raises(RefusedError) as raised:
        fake.brevo().senders()
    assert "unrecognised IP address [address]. If you" in raised.value.said
    with pytest.raises(RefusedError, match="does not allow this"):  # only what was seen
        fake.brevo().senders()


def test_a_client_for_what_is_stored_shows_no_address_whoever_asks(fake: FakeServices) -> None:
    """What is stored is read later, and nobody knows by whom."""
    alone = {"shows_addresses": lambda: True}
    asking = ((fake.buffer(**alone), "channels"), (fake.brevo(**alone), "senders"))
    for client, question in asking:
        for asked, shown in ((client, "192.0.2.17"), (client.hiding_addresses(), "[address]")):
            fake.asked_trouble.append(Trouble(403, {"message": "192.0.2.17 is new here."}))
            with pytest.raises(RefusedError) as raised:
                getattr(asked, question)()
            assert raised.value.said.endswith(f"says: {shown} is new here.")
        # It is the same account at the same place.
        assert getattr(client.hiding_addresses(), question)() == getattr(client, question)()


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("from 192.0.2.17.", "from [address]."),
        ("(2001:db8::17), or ::1", "([address]), or [address]"),
        ("::ffff:192.0.2.17 and 192.0.2.17:443", "[address] and [address]:443"),
        ("https://a.example at 12:30, version 1.2.3", "https://a.example at 12:30, version 1.2.3"),
        # Whatever stands right before or after an address, it is still one.
        ("IP192.0.2.17x and ip_192.0.2.17", "IP[address]x and ip_[address]"),
        ("2001:db8::17: not known", "[address]: not known"),
        ("address:2001:db8::17 is new", "address:[address] is new"),
        ("from 2001:db8::17.Add it, for=2001:db8::17:", "from [address].Add it, for=[address]:"),
        ("[2001:db8::17]:443 at 12:30:45", "[[address]]:443 at 12:30:45"),
    ],
)
def test_addresses_in_the_words_of_a_service(text: str, shown: str) -> None:
    assert BREVO.says({"message": text}) == f"Brevo says: {shown}"


def test_no_address_is_shown_in_a_long_answer_either() -> None:
    # Each address is shorter when it is hidden, so more of the answer moves into what is shown.
    said = BREVO.says({"message": "2001:db8:1:2:3:4:192.0.2.17 " * 80 + "198.51.100.4"})
    assert said == "Brevo says: " + ("[address] " * 80)[:300] + "..."


@pytest.mark.parametrize(
    ("link", "kept"),
    [
        ("https://x.example/acme/status/1", True),
        ("http://x.example/acme/status/1", False),
        ("javascript:alert(1)", False),
        ("data:text/html,<script>alert(1)</script>", False),
        ("https://x.example/a b", False),
        ("https://x.example/a\nb", False),
        ("https://x.example/" + "a" * 2_000, False),
        ("", False),
    ],
)
def test_a_link_from_buffer_is_an_address_with_https_or_nothing(link: str, kept: bool) -> None:
    # A page shows it as a link, and the answer of a service is not checked by anybody else.
    post = BufferPost.model_validate({"id": "p-1", "externalLink": link})
    assert post.external_link == (link if kept else None)


@pytest.mark.parametrize("key", ["", "  ", "two words", "line\nbreak", "k\u00e9y"])
def test_what_cannot_be_a_key(key: str) -> None:
    for client, setting in ((BufferClient, "CF_BUFFER_API_KEY"), (BrevoClient, "CF_BREVO_API_KEY")):
        with pytest.raises(ConfigurationError, match=f"^{setting} has a character that no key"):
            client(key)
    assert BrevoClient(f" {BREVO_KEY}\n")._service.key == BREVO_KEY


def test_the_words_of_a_service_are_one_short_line() -> None:
    says = BREVO.says
    assert says({"message": "a\x00\n b" + "c" * 400}) == f"Brevo says: a b{'c' * 297}..."
    assert says(None) == says([]) == says({"message": 3}) == says({"message": " "}) == ""


@pytest.mark.parametrize(
    ("headers", "seconds"),
    [
        ({"retry-after": "30", "x-sib-ratelimit-reset": "9"}, 30),
        ({"x-sib-ratelimit-reset": "9"}, 9),
        ({"x-sib-ratelimit-reset": "1893456000"}, None),  # a moment, and no pause
        ({"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, None),
        ({"retry-after": "-1"}, None),
        ({"retry-after": "nan"}, None),
        ({}, None),
    ],
)
def test_the_pause_that_an_answer_asks_for(headers: dict[str, str], seconds: float | None) -> None:
    assert outgoing.pause_of(headers) == seconds
