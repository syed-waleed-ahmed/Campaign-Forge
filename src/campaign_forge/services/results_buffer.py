"""What Buffer says about the posts of a campaign (ADR-075).

https://developers.buffer.com/guides/post-metrics.md. Two things there need care: one missing
post empties the answer about all of them, and a number that the network left out is a 0.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from functools import partial

from ..domain.delivery import Delivery, Destination
from ..domain.performance import Source
from ..exceptions import ResultSourceError
from ..tools.buffer import (
    BUFFER,
    MAX_POSTS,
    BufferChannel,
    BufferClient,
    BufferPost,
    MissingPostsError,
)
from ..tools.outgoing import shown_words
from .connectors import network_name
from .post_numbers import Asking, NoNumbers, Numbers, Reason, count_of
from .results_sources import Quota

_DAY_S = 24 * 60 * 60.0
#: How often one answer is asked for again without a post that Buffer does not have.
_REPEATS = 3
#: Of how many posts to remember that Buffer does not have them, for a day.
MOST_GONE = 5_000


class BufferPosts:
    id: Source = "buffer"
    name = "Buffer"
    destination = Destination.BUFFER
    #: Buffer takes 1,000 requests in 30 days for a channel. No counter in memory holds for so
    #: long, so 30 days with the most requests of a day stay below that. Where several share
    #: the server, one of them has half of a day: ten an hour alone would be the day of all
    #: after three hours.
    quota = Quota(tenant=10, server=30, server_s=_DAY_S, tenant_long=15)
    most = 2 * MAX_POSTS

    def __init__(
        self,
        client: BufferClient | None,
        channels: Callable[[Callable[[], None]], Sequence[BufferChannel]],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``channels``: gives the accounts in Buffer, and calls what it gets before a request."""
        self._client = client
        self._channels = channels
        self._gone = _GonePosts(clock)

    def requests(self, sent: Sequence[Delivery]) -> int:
        return math.ceil(sum(not self._known(delivery) for delivery in sent) / MAX_POSTS)

    def read(self, sent: Sequence[Delivery], asking: Asking) -> list[Numbers | NoNumbers]:
        why = {delivery.id: reason for delivery in sent if (reason := self._known(delivery))}
        posts = self._posts([d for d in sent if d.id not in why], why, asking)
        said = [
            NoNumbers(why[delivery.id], _network(delivery))
            if delivery.id in why
            else _said(delivery, posts[delivery.remote_id or ""])
            for delivery in sent
        ]
        clicked = {
            delivery.target
            for delivery, one in zip(sent, said, strict=True)
            if isinstance(one, Numbers) and one.clicks
        }
        return [
            _without_missing(one, reports_clicks=delivery.target in clicked)
            for delivery, one in zip(sent, said, strict=True)
        ]

    def _known(self, delivery: Delivery) -> Reason | None:
        """Why it makes no sense to ask for this post."""
        if delivery.remote_id is None:
            return "unknown"
        return "gone" if delivery.remote_id in self._gone else None

    def _posts(
        self, wanted: list[Delivery], why: dict[str, Reason], asking: Asking
    ) -> dict[str, BufferPost]:
        """The posts that Buffer has, by their id. ``why`` gets the reason of every other one,
        by the id of its delivery."""
        found: dict[str, BufferPost] = {}
        missing: list[Reason] = []
        accounts: set[str] | None = None
        repeats = 0
        while batch := wanted[:MAX_POSTS]:
            try:
                found |= asking.again(partial(self._ask, batch, asking))
                wanted = wanted[len(batch) :]
                continue
            except MissingPostsError as exc:
                error = exc
            if accounts is None:
                # An account that somebody removed can take many posts with it, and each of them
                # would need a repeat of its own.
                there = asking.again(partial(self._channels, asking.before))
                accounts = {channel.id for channel in there}
                for delivery in wanted:
                    if delivery.target not in accounts:
                        why[delivery.id] = "account_gone"
            named = {
                delivery.id: _reason(delivery, error)
                for delivery in batch
                if delivery.id not in why and delivery.remote_id in error.gone | error.hidden
            }
            why |= named
            missing += named.values()
            self._gone.add(d.remote_id for d in batch if named.get(d.id) == "gone" and d.remote_id)
            wanted = [delivery for delivery in wanted if delivery.id not in why]
            if named and wanted:
                repeats += 1
                if repeats > _REPEATS:
                    raise _too_many(missing, error)
        return found

    def _ask(self, batch: Sequence[Delivery], asking: Asking) -> dict[str, BufferPost]:
        assert self._client is not None  # without a key nobody asks
        asking.before()
        return self._client.posts([d.remote_id for d in batch if d.remote_id])


class _GonePosts:
    """The posts that Buffer did not have within the last day. A restart forgets them."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._until: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, post_ids: Iterable[str]) -> None:
        with self._lock:
            for post_id in post_ids:
                self._until.pop(post_id, None)
                self._until[post_id] = self._clock() + _DAY_S
            while len(self._until) > MOST_GONE:
                self._until.popitem(last=False)

    def __contains__(self, post_id: str) -> bool:
        with self._lock:
            return post_id in self._until and self._clock() < self._until[post_id]


def _reason(delivery: Delivery, error: MissingPostsError) -> Reason:
    return "gone" if delivery.remote_id in error.gone else "hidden"


def _too_many(missing: Sequence[Reason], error: MissingPostsError) -> ResultSourceError:
    """Why there is no answer after the last repeat. Only what is gone is remembered."""
    if gone := missing.count("gone"):
        these = "this one is" if gone == 1 else f"these {gone} are"
        return ResultSourceError(
            f"Buffer does not have {gone} of these posts any more, and there can be more. "
            f"Ask again: {these} left out then."
        )
    return ResultSourceError(
        f"Buffer does not show {len(missing)} of these posts to this key, and there can be more. "
        f"{BUFFER.allowed_help}",
        said=error.said,
    )


def _said(delivery: Delivery, post: BufferPost) -> Numbers | NoNumbers:
    """What Buffer says about a post. A 0 can still stand for a number that is missing."""
    channel = network_name(shown_words(post.service)) or _network(delivery)
    if post.notification == "notified":  # "Sent doesn't mean published"
        return NoNumbers("reminder", channel)
    if post.status != "sent" or post.sent_at is None:
        reason: Reason = "no_date" if post.status == "sent" else "not_out"
        return NoNumbers(reason, channel, shown_words(post.status))
    if post.metrics is None or post.metrics_updated_at is None:
        return NoNumbers("not_counted", channel)
    return Numbers(post.sent_at, channel, _count(post, "impressions"), _count(post, "clicks"))


def _without_missing(said: Numbers | NoNumbers, *, reports_clicks: bool) -> Numbers | NoNumbers:
    """Every number that somebody reported. "When the network leaves a value out of its report,
    the metric is still in the array with a value of 0."

    A post with 0 impressions has another number above 0, or it is left out: so that 0 is never
    a number. 0 clicks can be one, but only another post of the same account shows that its
    network reports them.
    """
    if isinstance(said, NoNumbers):
        return said
    if not said.impressions and not said.clicks:
        return NoNumbers("no_numbers", said.channel)
    return replace(
        said,
        impressions=said.impressions or None,
        clicks=said.clicks if said.clicks or reports_clicks else None,
    )


def _count(post: BufferPost, kind: str) -> int | None:
    found = (m.value for m in post.metrics or () if m.type == kind and m.unit == "count")
    return count_of(next(found, None))


def _network(delivery: Delivery) -> str:
    """The network in "EcoSip on LinkedIn", for a post that Buffer says nothing about."""
    return delivery.target_name.rpartition(" on ")[2]
