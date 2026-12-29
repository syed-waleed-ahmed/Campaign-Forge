"""What a plan does with the channels that the brief names, in words.

The type of a campaign decides which texts there are. So a brief can name a channel that no
text is for, and a writer can have no channel of its own. Both are said before the run.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from ..agents.channels import (
    ANY_AD,
    ANY_NETWORK,
    ad_channels,
    is_email,
    is_unknown,
    social_channels,
    takes_ads,
    takes_posts,
)
from ..agents.schemas import ADS_KIND, EMAIL_KIND, SOCIAL_KIND


def channel_note(channels: Sequence[str], written: Collection[str], known: Collection[str]) -> str:
    """What to know about the channels before a run ("" if every one of them gets a text).

    ``written`` are the kinds of texts in the plan, ``known`` those of the campaign type.
    """
    posts = social_channels(channels) if SOCIAL_KIND in written else []
    ads = ad_channels(channels) if ADS_KIND in written else []
    emails = [name for name in channels if is_email(name)] if EMAIL_KIND in written else []
    left = [name for name in channels if name not in {*posts, *ads, *emails}]
    said = []
    if left:
        said.append(f"This plan has no ads, posts or emails for: {', '.join(left)}.")
    if EMAIL_KIND in known and any(is_email(n) and n.casefold() != "email" for n in left):
        said.append('For an email sequence, the brief needs the channel "email".')
    if (posts or ads) and (unsure := [name for name in left if is_unknown(name)]):
        said.append(
            f"The app does not know what is published on {' or '.join(unsure)}. To get posts or "
            'ads for a channel, add "social" or "ads" to its name.'
        )
    general = [
        text
        for text, chosen, whole in (("posts", posts, ANY_NETWORK), ("ads", ads, ANY_AD))
        if chosen == [whole] and whole not in channels
    ]
    if general:
        said.append(
            f"The brief names no channel for {' and '.join(general)}, so they are not written "
            "for one platform."
        )
    return " ".join(said)


def platforms_for(kind: str, channels: Sequence[str]) -> list[str]:
    """The channels to offer when a person chooses the platform of an ad or a post. One that
    says nothing is offered too, because the person knows what it is."""
    takes = {ADS_KIND: takes_ads, SOCIAL_KIND: takes_posts}.get(kind)
    return [name for name in channels if takes and (takes(name) or is_unknown(name))]
