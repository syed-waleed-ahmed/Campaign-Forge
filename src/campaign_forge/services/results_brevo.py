"""What Brevo says about the emails of a campaign (ADR-075).

https://developers.brevo.com/reference/get-email-campaign. An email has clicks and no
impressions: Brevo knows how many were delivered and opened, but not how many were seen.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from functools import partial

from ..domain.delivery import Delivery, Destination
from ..domain.performance import Source
from ..exceptions import ServiceError
from ..tools.brevo import BrevoCampaign, BrevoClient
from ..tools.outgoing import shown_words
from .post_numbers import Asking, NoNumbers, Numbers, Reason, count_of, in_utc
from .results_sources import Quota

_CHANNEL = "Email"
#: The ids of Brevo are small numbers, so after a change of the account the same one can be
#: another email. One of ours was made when it was sent from here, give or take a wrong clock.
_MADE_WITHIN = timedelta(days=1)
#: What Brevo calls an email that can have gone out. It gives the date only for the first.
_CAN_BE_OUT = frozenset({"sent", "archive"})


class BrevoEmails:
    id: Source = "brevo"
    name = "Brevo"
    destination = Destination.BREVO
    #: Brevo takes 100 requests of this kind in an hour. Drafts need some of them too.
    quota = Quota(tenant=30, server=60)
    #: Each takes a request of its own.
    most = 20

    def __init__(self, client: BrevoClient | None) -> None:
        self._client = client

    def requests(self, sent: Sequence[Delivery]) -> int:
        return sum(delivery.remote_id is not None for delivery in sent)

    def read(self, sent: Sequence[Delivery], asking: Asking) -> list[Numbers | NoNumbers]:
        return [self._said(delivery, asking) for delivery in sent]

    def _said(self, delivery: Delivery, asking: Asking) -> Numbers | NoNumbers:
        if delivery.remote_id is None:
            return NoNumbers("unknown", _CHANNEL)
        try:
            email = asking.again(partial(self._ask, int(delivery.remote_id), asking))
        except ServiceError as exc:
            if exc.http_status != 404:
                raise
            return NoNumbers("gone", _CHANNEL)
        if not _is_ours(email, delivery):
            return NoNumbers("gone", _CHANNEL)
        if email.sent_at is None:
            reason: Reason = "no_date" if email.status in _CAN_BE_OUT else "not_out"
            return NoNumbers(reason, _CHANNEL, shown_words(email.status))
        if email.stats is None or not email.stats.sent:
            return NoNumbers("not_counted", _CHANNEL)
        # "Number of total clicks for the campaign". Its other one counts readers who clicked.
        clicks = count_of(email.stats.clickers)
        if clicks is None:
            return NoNumbers("no_numbers", _CHANNEL)
        return Numbers(email.sent_at, _CHANNEL, impressions=None, clicks=clicks)

    def _ask(self, email_id: int, asking: Asking) -> BrevoCampaign:
        assert self._client is not None  # without a key nobody asks
        asking.before()
        return self._client.campaign(email_id)


def _is_ours(email: BrevoCampaign, delivery: Delivery) -> bool:
    if email.created_at is None:
        return True
    asked_at = delivery.last_attempt_at or delivery.created_at
    return abs(in_utc(email.created_at) - in_utc(asked_at)) <= _MADE_WITHIN
