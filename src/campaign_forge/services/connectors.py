"""Approved posts go to Buffer, and approved emails to Brevo (ADR-070).

A person sends every single one, and sees before what will go. Both arrive as drafts; a post
can also be planned for its day. Neither is published or sent from here.

Buffer and Brevo cannot tell a repeat, so nothing is sent twice by itself: see
:mod:`.deliveries`. The approval is read again right before a request leaves, and the words
have to be the ones that the person sent off.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock_time
from typing import Generic, TypeVar

from ..agents.channels import fits, takes_posts
from ..agents.fields import prose
from ..agents.schemas.content import X_POST_LIMIT
from ..agents.schemas.web_content import REPURPOSE_LIMITS
from ..config import Settings
from ..domain.delivery import Delivery, DeliveryMode, DeliveryStatus, Destination, Handover
from ..domain.scope import Scope
from ..evaluation.placeholders import find_placeholders
from ..exceptions import ConfigurationError, ConflictError, NotFoundError, ServiceError
from ..exports import markdown_to_html
from ..storage import DeliveryStore
from ..tools.brevo import BREVO, BrevoClient, BrevoSender, NewEmail
from ..tools.buffer import BUFFER, BufferChannel, BufferClient, NewPost
from ..tools.outgoing import InDoubtError, NotSentError
from .deliveries import Attempt, DeliveryQueue, Depart, utc_now
from .parts import PartKind
from .publishing import Entry, PublishingService, email_html, email_of, post_of, post_text
from .webhooks import ApprovedText, FindApproved, approved_now, not_approved

#: Channels and senders change rarely, and every question counts for the limit of the service.
_KEPT_FOR = timedelta(minutes=2)
#: A post cannot be planned for a moment that is nearer than this.
_NOT_BEFORE = timedelta(minutes=1)
#: Clocks on this planet are at most this far from UTC, behind it and before it.
_LAST_ZONE, _FIRST_ZONE = timedelta(hours=12), timedelta(hours=14)

#: How people write the networks of Buffer. Any other is written as Buffer does.
_NETWORKS = {
    "bluesky": "Bluesky",
    "facebook": "Facebook",
    "googlebusiness": "Google Business",
    "instagram": "Instagram",
    "linkedin": "LinkedIn",
    "mastodon": "Mastodon",
    "pinterest": "Pinterest",
    "startPage": "Start Page",
    "threads": "Threads",
    "tiktok": "TikTok",
    "twitter": "X",
    "whatsapp": "WhatsApp",
    "youtube": "YouTube",
}
#: No post without a picture or a video is possible there.
_NEEDS_MEDIA = frozenset({"instagram", "pinterest", "tiktok", "youtube"})
_LIMITS = {
    "twitter": X_POST_LIMIT,
    "instagram": REPURPOSE_LIMITS["instagram_caption"],
    "linkedin": REPURPOSE_LIMITS["linkedin_post"],
}
#: X counts every address as this many characters.
_X_LINK_CHARS = 23
#: What Facebook and Instagram treat as another kind of post, which a person sets in Buffer.
_OTHER_KINDS = ("reel", "story", "stories")
#: What Buffer calls a post that goes out without a person.
_GOES_OUT = frozenset({"scheduled", "sending", "sent"})
#: The link of a campaign is not a part of what is approved, and it can change at any time.
_CHANGED = (
    "Not sent: its words or its link are no longer the ones that were sent off. Open it and "
    "send it again."
)

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


@dataclass(frozen=True)
class Connection:
    connected: bool
    #: Why it is off, although its key is set.
    problem: str | None = None


@dataclass(frozen=True)
class Clients:
    """The services that have a key. Tests pass clients of their own."""

    buffer: BufferClient | None = None
    brevo: BrevoClient | None = None
    #: What is wrong with a key, by the destination.
    problems: tuple[tuple[Destination, str], ...] = ()

    @classmethod
    def configured(cls, settings: Settings, *, alone: Callable[[], bool]) -> Clients:
        """An empty key is none: its service is not connected, which is no problem.

        The words of a service can have the address of this server in them. Only somebody who
        has the server to themselves (``alone``) sees it, and only in an answer: what is stored
        of these words never has it.
        """
        buffer = brevo = None
        problems = []
        try:
            if key := (settings.secret("buffer_api_key") or "").strip():
                buffer = BufferClient(key, replace(BUFFER, shows_addresses=alone))
        except ConfigurationError as exc:
            problems.append((Destination.BUFFER, str(exc)))
        try:
            if key := (settings.secret("brevo_api_key") or "").strip():
                brevo = BrevoClient(key, replace(BREVO, shows_addresses=alone))
        except ConfigurationError as exc:
            problems.append((Destination.BREVO, str(exc)))
        for destination, problem in problems:
            logger.warning("%s is off: %s", destination.label, problem)
        return cls(buffer, brevo, tuple(problems))


@dataclass(frozen=True)
class Past:
    """What became of a post in one channel, or of an email in Brevo, so far."""

    #: What was made of this version there, or may have been.
    there: Delivery | None = None
    #: Why the last try did not get there. Empty if it did.
    failure: str = ""

    @classmethod
    def of(cls, deliveries: list[Delivery]) -> Past:
        """``deliveries``: newest first."""
        if not deliveries:
            return cls()
        failed = DeliveryStatus.FAILED
        there = next((d for d in deliveries if d.status is not failed), None)
        return cls(there, deliveries[0].error if deliveries[0].status is failed else "")


@dataclass(frozen=True)
class ChannelChoice:
    """A channel for one post, and what holds for the post there."""

    channel: BufferChannel
    network: str
    #: The post is for this network.
    fits: bool
    #: Why nothing can go there.
    problem: str | None
    #: As the network counts it, and what it takes at most, if this app knows that.
    length: int
    limit: int | None
    #: Why it cannot be planned for its day.
    only_draft: tuple[str, ...]
    notes: tuple[str, ...]
    past: Past

    @property
    def name(self) -> str:
        return f"{self.channel.title} on {self.network}"


@dataclass(frozen=True)
class PostOffer:
    """A post as Buffer will get it, and where it can go."""

    entry: Entry
    text: str
    picture: str
    choices: tuple[ChannelChoice, ...]


@dataclass(frozen=True)
class EmailOffer:
    """An email as Brevo will get it, and who can send it."""

    entry: Entry
    subject: str
    preview_text: str
    #: The body and the call to action. No markup of the text gets through.
    html: str
    notes: tuple[str, ...]
    #: Only those that Brevo sends from.
    senders: tuple[BrevoSender, ...]
    past: Past


class _Kept(Generic[_T]):
    """The last answer of a service, for a short time. An empty one is not kept: the person is
    probably connecting something at this moment."""

    def __init__(self, ask: Callable[[], tuple[_T, ...]], clock: Callable[[], datetime]) -> None:
        self._ask = ask
        self._clock = clock
        self._lock = threading.Lock()
        self._found: tuple[_T, ...] = ()
        self._until: datetime | None = None

    def get(self, ask: Callable[[], tuple[_T, ...]] | None = None) -> tuple[_T, ...]:
        """``ask``: another way to ask for the same, if it has to be asked for."""
        with self._lock:
            if self._until is None or not self._found or self._clock() >= self._until:
                self._found = (ask or self._ask)()
                self._until = self._clock() + _KEPT_FOR
            return self._found


class ConnectorService:
    def __init__(
        self,
        store: DeliveryStore,
        clients: Clients,
        find_approved: FindApproved,
        publishing: PublishingService,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._find_approved = find_approved
        self._publishing = publishing
        self._clock = clock
        self._buffer, self._brevo = clients.buffer, clients.brevo
        self._problems = dict(clients.problems)
        self._channels = _Kept(clients.buffer.channels, clock) if clients.buffer else None
        self._senders = _Kept(clients.brevo.senders, clock) if clients.brevo else None
        connected = {Destination.BUFFER: clients.buffer, Destination.BREVO: clients.brevo}
        self._destinations = tuple(name for name, client in connected.items() if client)
        self._queue = DeliveryQueue(
            store, "connectors", self._destinations, self._attempt, clock=clock
        )

    def connection(self, destination: Destination) -> Connection:
        return Connection(destination in self._destinations, self._problems.get(destination))

    # ------------------------------------------------------------------ #
    # For people
    # ------------------------------------------------------------------ #
    def post_offer(
        self, scope: Scope, campaign_id: str, item_id: str, version: int, part: int
    ) -> PostOffer:
        """What would go to Buffer for one post, and the channels it can go to.

        Raises:
            ConflictError: if Buffer is not connected, or nobody approved this version.
            NotFoundError: if the caller has no such post.
            ServiceError: if Buffer does not name its channels.
        """
        text, entry = self._approved(Destination.BUFFER, scope, campaign_id, item_id, version, part)
        past = self._store.of_part(scope, campaign_id, item_id, version, Destination.BUFFER, part)
        assert self._channels is not None  # _approved
        choices = [
            self._choice(text, entry, channel, past) for channel in self._ask(self._channels)
        ]
        choices.sort(key=lambda choice: (not choice.fits, choice.network, choice.channel.title))
        return PostOffer(entry, post_text(entry), post_of(entry).visual_idea, tuple(choices))

    def email_offer(
        self, scope: Scope, campaign_id: str, item_id: str, version: int, part: int
    ) -> EmailOffer:
        """What would go to Brevo for one email, and the senders it can come from.

        Raises:
            ConflictError, NotFoundError, ServiceError: as in :meth:`post_offer`.
        """
        text, entry = self._approved(Destination.BREVO, scope, campaign_id, item_id, version, part)
        past = self._store.of_part(scope, campaign_id, item_id, version, Destination.BREVO, part)
        assert self._senders is not None  # _approved
        senders = tuple(sender for sender in self._ask(self._senders) if sender.active)
        email = email_of(entry)
        action = f"**{email.call_to_action}**"
        if entry.link:
            action += f"\n\n<{entry.link}>"
        return EmailOffer(
            entry,
            email.subject,
            email.preview_text,
            markdown_to_html(f"{prose(email.body)}\n\n{action}"),
            tuple(_email_notes(text, entry)),
            senders,
            Past.of(past),
        )

    def send_post(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        version: int,
        part: int,
        *,
        channel_id: str,
        due_at: datetime | None = None,
        after: str | None = None,
    ) -> Delivery:
        """Send an approved post to a channel in Buffer, in the background.

        ``due_at``: Buffer publishes it then, which has to be on its day in the calendar.
        Without it, it is a draft. ``after`` is the id of what is there already, if the person
        wants it a second time.

        Raises:
            ConflictError: if that is not possible, or it was sent already.
            NotFoundError, ServiceError: as in :meth:`post_offer`.
        """
        text, entry = self._approved(Destination.BUFFER, scope, campaign_id, item_id, version, part)
        channel = self._channel(channel_id)
        if channel is None:
            raise ConflictError("Buffer does not have this channel any more. Choose another one.")
        choice = self._choice(text, entry, channel, [])
        if choice.problem:
            raise ConflictError(choice.problem)
        if due_at is not None and (problem := self._not_then(choice, entry, due_at)):
            raise ConflictError(problem)
        return self._queued(
            scope,
            text,
            Handover(
                destination=Destination.BUFFER,
                part=part,
                target=channel.id,
                target_name=choice.name,
                mode=DeliveryMode.SCHEDULED if due_at else DeliveryMode.DRAFT,
                due_at=due_at,
                digest=_digest(post_text(entry)),
            ),
            after,
        )

    def send_email(
        self,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        version: int,
        part: int,
        *,
        sender_id: int,
        after: str | None = None,
    ) -> Delivery:
        """Send an approved email to Brevo as a draft, in the background.

        Raises:
            ConflictError, NotFoundError, ServiceError: as in :meth:`send_post`.
        """
        text, entry = self._approved(Destination.BREVO, scope, campaign_id, item_id, version, part)
        assert self._senders is not None  # _approved
        for sender in self._ask(self._senders):
            if sender.id == sender_id and sender.active:
                break
        else:
            raise ConflictError("Brevo does not send from this address. Choose another one.")
        name = f"{sender.name} <{sender.email}>" if sender.name else sender.email
        return self._queued(
            scope,
            text,
            Handover(
                destination=Destination.BREVO,
                part=part,
                target=str(sender.id),
                target_name=name,
                digest=_email_digest(_new_email(text, entry, sender.id)),
            ),
            after,
        )

    def sent(self, scope: Scope, campaign_id: str) -> list[Delivery]:
        """Where the posts and emails of a campaign stand: the last delivery of each, for every
        version and every channel.

        Raises:
            NotFoundError: if the caller has no such campaign.
        """
        return self._store.parts_of(scope, campaign_id)

    def channels(self, before: Callable[[], None]) -> tuple[BufferChannel, ...]:
        """The accounts in Buffer. What it said within the last two minutes is enough; if it has
        to be asked, ``before`` is called right before every request.

        Raises:
            ServiceError: if Buffer does not name them.
        """
        buffer = self._buffer
        assert buffer is not None and self._channels is not None  # nobody asks without a key
        return self._channels.get(lambda: buffer.channels(before))

    # ------------------------------------------------------------------ #
    # The sender
    # ------------------------------------------------------------------ #
    def start(self) -> None:
        """Send in the background from now on, first what an earlier server left."""
        if self._destinations:
            self._queue.start()

    def close(self, timeout: float = 5.0) -> None:
        """Stop. If a request is on its way, the next server says that its end is not known."""
        self._queue.close(timeout)

    def send_next(self) -> bool:
        """Make one attempt for the delivery that is due first. False if none is."""
        return bool(self._destinations) and self._queue.send_next()

    def _attempt(self, scope: Scope, delivery: Delivery, now: datetime, depart: Depart) -> Attempt:
        """One try to send. What a service says to it is stored with the delivery and in the
        history, and who reads that later may share the server by then. So the sender asks with
        clients that show no IP address, whoever uses the server at this moment."""
        try:
            if delivery.destination is Destination.BUFFER:
                return self._make_post(scope, delivery, depart)
            return self._make_email(scope, delivery, depart)
        except NotFoundError:
            return Attempt(DeliveryStatus.FAILED, "The text does not exist any more.")
        except NotSentError as exc:
            pause = timedelta(seconds=min(exc.pause_s or 0.0, timedelta(days=2).total_seconds()))
            return _failed(DeliveryStatus.WAITING, exc, pause)
        except InDoubtError as exc:
            in_doubt = f"{exc.message} {delivery.destination.in_doubt}"
            return Attempt(DeliveryStatus.UNKNOWN, in_doubt, exc.said, exc.http_status)
        except ServiceError as exc:
            return _failed(DeliveryStatus.FAILED, exc)

    def _text_now(self, scope: Scope, delivery: Delivery) -> tuple[ApprovedText, Entry] | Attempt:
        """The text of a delivery and its place in the calendar, if it may go out at this
        moment. If not, how the attempt ends."""
        text = approved_now(self._find_approved, scope, delivery)
        if isinstance(text, Attempt):
            return text
        assert delivery.part is not None  # the webhook alone takes whole texts
        return text, self._publishing.entry(scope, text.campaign, text.content, delivery.part)

    def _make_post(self, scope: Scope, delivery: Delivery, depart: Depart) -> Attempt:
        assert self._buffer is not None  # its destination is connected
        buffer = self._buffer.hiding_addresses()  # see _attempt
        found = self._text_now(scope, delivery)
        if isinstance(found, Attempt):
            return found  # Buffer is not even asked
        try:
            channel = self._channel(delivery.target, buffer)
        except InDoubtError as exc:  # a question makes nothing, so it may be asked again
            return _failed(DeliveryStatus.WAITING, exc)
        if channel is None:
            return Attempt(DeliveryStatus.FAILED, "Buffer does not have this channel any more.")
        # Buffer may have taken its time with that answer. From here to the request only this
        # server is read, so the approval is the one of this moment.
        found = self._text_now(scope, delivery)
        if isinstance(found, Attempt):
            return found
        text, entry = found
        choice = self._choice(text, entry, channel, [])
        problem = choice.problem
        if delivery.due_at is not None:
            problem = problem or self._not_then(choice, entry, delivery.due_at)
        if problem:
            return Attempt(DeliveryStatus.FAILED, f"Not sent: {problem}")
        words = post_text(entry)
        if delivery.digest != _digest(words):
            return Attempt(DeliveryStatus.FAILED, _CHANGED)
        depart()
        made = buffer.create_post(NewPost(channel, words, delivery.due_at))
        if delivery.due_at is None and made.status in _GOES_OUT:
            # It was to be a draft. Whatever Buffer made of it, a person has to see it now.
            return Attempt(
                DeliveryStatus.UNKNOWN,
                f"Buffer made this post, but calls it {made.status} and not a draft. "
                "Look in Buffer now.",
                http_status=200,
                remote_id=made.id,
                remote_url=made.external_link,
            )
        return Attempt(
            DeliveryStatus.DELIVERED,
            http_status=200,
            remote_id=made.id,
            remote_url=made.external_link,
        )

    def _make_email(self, scope: Scope, delivery: Delivery, depart: Depart) -> Attempt:
        assert self._brevo is not None  # its destination is connected
        brevo = self._brevo.hiding_addresses()  # see _attempt
        found = self._text_now(scope, delivery)
        if isinstance(found, Attempt):
            return found
        text, entry = found
        email = _new_email(text, entry, int(delivery.target))
        if delivery.digest != _email_digest(email):
            return Attempt(DeliveryStatus.FAILED, _CHANGED)
        depart()
        made = brevo.create_draft(email)
        return Attempt(DeliveryStatus.DELIVERED, http_status=201, remote_id=str(made))

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _approved(
        self,
        destination: Destination,
        scope: Scope,
        campaign_id: str,
        item_id: str,
        version: int,
        part: int,
    ) -> tuple[ApprovedText, Entry]:
        """A post for Buffer or an email for Brevo, if it may go out."""
        text = self._find_approved(scope, campaign_id, item_id, version)
        if destination not in self._destinations:
            raise ConflictError(
                self._problems.get(destination)
                or f"{destination.label} is not connected to this server."
            )
        if text is None:
            raise not_approved(version)
        entry = self._publishing.entry(scope, text.campaign, text.content, part)
        wanted: PartKind = "post" if destination is Destination.BUFFER else "email"
        if entry.part.kind != wanted:
            raise ConflictError(f"{destination.label} takes only {wanted}s from here.")
        return text, entry

    def _queued(
        self, scope: Scope, text: ApprovedText, handover: Handover, after: str | None
    ) -> Delivery:
        item = text.content.item
        delivery = self._store.add_part(
            scope,
            item.campaign_id,
            item.id,
            text.content.version.number,
            handover,
            campaign_name=text.campaign.name,
            title=text.content.title,
            at=self._clock(),
            after=after,
        )
        self._queue.wake()
        return delivery

    def _ask(
        self, kept: _Kept[_T], ask: Callable[[], tuple[_T, ...]] | None = None
    ) -> tuple[_T, ...]:
        try:
            return kept.get(ask)
        except ServiceError as exc:
            logger.warning("%s", exc.message)
            raise

    def _channel(self, channel_id: str, asking: BufferClient | None = None) -> BufferChannel | None:
        """``asking``: who asks Buffer if its last answer is too old, in the place of the client
        that answers a person."""
        assert self._channels is not None  # its destination is connected
        channels = self._ask(self._channels, asking.channels if asking else None)
        return next((c for c in channels if c.id == channel_id), None)

    def _choice(
        self, text: ApprovedText, entry: Entry, channel: BufferChannel, past: list[Delivery]
    ) -> ChannelChoice:
        network = network_name(channel.service)
        length, limit = _length(entry, channel.service), _LIMITS.get(channel.service)
        return ChannelChoice(
            channel,
            network,
            fits=fits(channel.service, [entry.part.channel], takes_posts),
            problem=_unusable(channel),
            length=length,
            limit=limit,
            only_draft=tuple(self._only_draft(text, entry, network, channel.service)),
            notes=tuple(_post_notes(entry, channel)),
            past=Past.of([d for d in past if d.target == channel.id]),
        )

    def _only_draft(
        self, text: ApprovedText, entry: Entry, network: str, service: str
    ) -> list[str]:
        reasons = []
        if text.content.version.simulated:
            reasons.append("The offline demo wrote this text, so nobody should publish it.")
        if entry.date is None:
            reasons.append("The campaign has no first day, so the post has no date.")
        elif self._clock() >= _midnight(entry.date) + timedelta(days=1) + _LAST_ZONE:
            reasons.append("Its day has passed.")
        if service in _NEEDS_MEDIA:
            reasons.append(f"{network} needs a picture or a video, and this app makes none.")
        limit = _LIMITS.get(service)
        if limit is not None and (over := _length(entry, service) - limit) > 0:
            what = "character" if over == 1 else "characters"
            reasons.append(f"It is {over} {what} longer than {network} allows.")
        return reasons

    def _not_then(self, choice: ChannelChoice, entry: Entry, due_at: datetime) -> str | None:
        """Why Buffer cannot publish the post at this moment."""
        if choice.only_draft:
            return f"It can only be a draft. {' '.join(choice.only_draft)}"
        assert entry.date is not None  # only_draft
        start = _midnight(entry.date)
        # The channel has a time zone, and not every system knows them all. The page does.
        if not start - _FIRST_ZONE <= due_at < start + timedelta(days=1) + _LAST_ZONE:
            return "This time is not on the day of the post."
        if due_at < self._clock() + _NOT_BEFORE:
            return "This time has passed."
        return None


def network_name(service: str) -> str:
    """A network of Buffer, as people write it."""
    return _NETWORKS.get(service, service)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, clock_time(), timezone.utc)


def _failed(status: DeliveryStatus, exc: ServiceError, pause: timedelta = timedelta()) -> Attempt:
    return Attempt(status, exc.message, exc.said, exc.http_status, pause)


def _digest(*words: str) -> str:
    """What stands for the words of a post or an email as they go out."""
    return hashlib.sha256("\x1f".join(words).encode()).hexdigest()


def _new_email(text: ApprovedText, entry: Entry, sender_id: int) -> NewEmail:
    """The email of an entry as Brevo gets it."""
    email = email_of(entry)
    return NewEmail(
        # A person finds it by its name, and the tag is the one in its link.
        name=f"{text.campaign.name}: {email.subject} ({entry.tag})",
        subject=email.subject,
        preview_text=email.preview_text,
        html=email_html(email, entry.link, entry.content.version, with_preview=False),
        sender_id=sender_id,
    )


def _email_digest(email: NewEmail) -> str:
    return _digest(email.name, email.subject, email.preview_text, email.html)


def _length(entry: Entry, service: str) -> int:
    length = len(post_text(entry))
    if service == "twitter" and entry.link:
        length += _X_LINK_CHARS - len(entry.link)
    return length


def _unusable(channel: BufferChannel) -> str | None:
    if channel.is_disconnected:
        return "Buffer has lost the connection to this channel. Connect it again in Buffer."
    if channel.is_locked:
        return "This channel is locked in Buffer."
    return None


def _post_notes(entry: Entry, channel: BufferChannel) -> list[str]:
    notes = []
    kind = entry.part.format.casefold()
    if channel.by_hand:
        notes.append(
            "Buffer cannot publish on this channel by itself. It reminds you to do it by hand."
        )
    if channel.service in ("facebook", "instagram") and any(k in kind for k in _OTHER_KINDS):
        notes.append(f"It is planned as a {kind}. Buffer gets it as a usual post: change it there.")
    return notes


def _email_notes(text: ApprovedText, entry: Entry) -> list[str]:
    notes = []
    if text.content.version.simulated:
        notes.append("The offline demo wrote this text, so nobody should send it.")
    email = email_of(entry)
    whole = "\n".join((email.subject, email.preview_text, email.body, email.call_to_action))
    fields = dict.fromkeys(found.quote for found in find_placeholders(whole))
    if fields:
        notes.append(
            f"To fill in: {', '.join(fields)}. Brevo writes the fields of a contact in its own "
            "way, so put them in there."
        )
    return notes
