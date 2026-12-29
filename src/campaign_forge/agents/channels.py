"""Which channels of a brief get posts, and which get ads.

A brief names its channels in free words, such as "instagram, google ads, newsletter". Posts
are for social networks, ads for places that sell them, and emails have a writer of their own.
Code decides it from the names, so that the prompt and the contract of an answer agree. A name
that says nothing is used only if the brief has no better one. What a writer does not get is
said in a note of its step (:func:`channel_note`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence

#: Validation-context key with the channels that a model was asked for.
ASKED_CHANNELS = "asked_channels"
#: At most this many channels get ads (2 variants each fits the 12-variant pack).
MAX_AD_CHANNELS = 6
#: What a writer gets if the brief has no channel for it. They stand for all of their kind.
ANY_NETWORK, ANY_AD = "social media", "online ads"

#: Social networks, by how people write them.
_NETWORKS = {
    "facebook": r"facebook|\bfb\b|\bmeta\b",
    "instagram": r"instagram|\binsta\b|\big\b|\bmeta\b",
    "linkedin": r"linkedin",
    "x": r"twitter|\bx\b",
    "tiktok": r"tik ?tok",
    "youtube": r"youtube|\byt\b",
    "pinterest": r"pinterest",
    "snapchat": r"snapchat",
    "reddit": r"reddit",
    "threads": r"\bthreads\b",
    "bluesky": r"bluesky",
    "mastodon": r"mastodon",
    "telegram": r"telegram",
    "whatsapp": r"whatsapp",
    "discord": r"discord",
    "tumblr": r"tumblr",
    "twitch": r"twitch",
}
#: Networks where a company cannot simply book an ad. "telegram ads" still gets one.
_WITHOUT_ADS = {"bluesky", "mastodon", "telegram", "whatsapp", "discord", "tumblr", "twitch"}
_SEARCH = {"google": r"google|\bsearch\b", "bing": r"\bbing\b"}
_PLATFORMS = {**_NETWORKS, **_SEARCH}

_EMAIL_RE = re.compile(r"\be[- ]?mail|newsletter|\bmailing\b")
#: Any network, without saying which.
_SOCIAL_RE = re.compile(r"\bsocial\b")
_COMMUNITY_RE = re.compile(r"\bcommunit(?:y|ies)\b")
_PAID_RE = re.compile(
    r"\b(?:ads?|adverts?|advertising|adwords|ppc|sem|paid|sponsored|promoted|display|banners?|"
    r"retargeting|remarketing)\b"
)
#: What nobody can buy an ad in, such as "facebook group" or "organic search".
_UNPAID_RE = re.compile(r"\b(?:posts?|organic|groups?|communit(?:y|ies)|pages?|profiles?)\b")


def is_email(name: str) -> bool:
    return bool(_EMAIL_RE.search(_plain(name)))


def takes_posts(name: str) -> bool:
    """Whether posts are published there: "tiktok" and "facebook group", not "facebook ads"."""
    text = _plain(name)
    network = _platforms(name) & _NETWORKS.keys()
    if is_email(name) or not (network or _SOCIAL_RE.search(text) or _COMMUNITY_RE.search(text)):
        return False
    return not _PAID_RE.search(text) or bool(_UNPAID_RE.search(text))


def takes_ads(name: str) -> bool:
    """Whether one can buy an ad there: "instagram" and "google ads", not "facebook group"."""
    text = _plain(name)
    if is_email(name):
        return False
    if _PAID_RE.search(text):
        return True
    sold = _platforms(name) - _WITHOUT_ADS or _SOCIAL_RE.search(text)
    return bool(sold) and not _UNPAID_RE.search(text)


def is_unknown(name: str) -> bool:
    """Whether the name does not say what is published there, such as "webinar"."""
    return not (is_email(name) or takes_posts(name) or takes_ads(name))


def social_channels(channels: Sequence[str]) -> list[str]:
    """The channels that get posts: the social networks of the brief. Without one, the names
    that say nothing, and without those :data:`ANY_NETWORK`."""
    return _chosen(channels, takes_posts, ANY_NETWORK)


def ad_channels(channels: Sequence[str]) -> list[str]:
    """The channels that get ads, at most :data:`MAX_AD_CHANNELS`: where one can buy them.
    Without one, the names that say nothing, and without those :data:`ANY_AD`."""
    return _chosen(channels, takes_ads, ANY_AD)[:MAX_AD_CHANNELS]


def fits(platform: str, chosen: Iterable[str], takes: Callable[[str], bool]) -> bool:
    """Whether a text for ``platform`` is for one of the ``chosen`` channels.

    A model writes a name in its own way: "Instagram Reels" is for "instagram". If a chosen
    name is no single platform, such as "social media", every platform of that kind is right.
    """
    names, theirs = list(chosen), _platforms(platform)
    if any(_plain(platform) == _plain(name) or theirs & _platforms(name) for name in names):
        return True
    if all(_platforms(name) for name in names):
        return False
    return takes(platform) or is_unknown(platform)


def channel_note(channels: Sequence[str], chosen: Sequence[str], what: str) -> str:
    """What a writer of ``what`` ("posts" or "ads") was not given, in words ("" if nothing)."""
    left = [name for name in channels if name not in chosen]
    if not left and not any(map(is_unknown, chosen)):
        return ""
    if chosen[0] in (ANY_NETWORK, ANY_AD) and chosen[0] not in channels:
        where = "names no social network" if what == "posts" else "names no place that sells ads"
        return f"no {what} for {', '.join(left)}; the brief {where}, so these fit any"
    said = [f"no {what} for {', '.join(left)}"] if left else []
    if len(chosen) == MAX_AD_CHANNELS and what == "ads" and any(map(takes_ads, left)):
        said.append(f"at most {MAX_AD_CHANNELS} channels get ads")
    if unsure := [name for name in channels if is_unknown(name)]:
        said.append(f"the app does not know if these take {what}: {', '.join(unsure)}")
    return "; ".join(said)


def _chosen(channels: Sequence[str], takes: Callable[[str], bool], general: str) -> list[str]:
    own = [name for name in channels if takes(name)]
    return own or [name for name in channels if is_unknown(name)] or [general]


def _platforms(name: str) -> set[str]:
    text = _plain(name)
    return {key for key, pattern in _PLATFORMS.items() if re.search(pattern, text)}


def _plain(name: str) -> str:
    return " ".join(name.casefold().replace("_", " ").split())
