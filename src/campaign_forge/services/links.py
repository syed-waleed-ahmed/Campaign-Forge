"""Links that say which text brought a visitor (ADR-056).

The names are the ones that web analytics tools read: ``utm_source`` is the place,
``utm_medium`` the way, ``utm_campaign`` the campaign and ``utm_content`` the text with its
version. Everything is in the address itself: nothing is counted here.
"""

from __future__ import annotations

import re
from urllib.parse import quote, unquote_plus, urlsplit, urlunsplit

from ..exceptions import InvalidAddressError
from .parts import Part, PartKind, Tag

MAX_URL_CHARS = 2000
_MEDIUM: dict[PartKind, str] = {"ad": "paid", "post": "social", "email": "email"}
_TAGS = ("utm_source", "utm_medium", "utm_campaign", "utm_content")


def landing_address(text: str) -> str:
    """The address of the landing page, if it is one that people can open.

    Raises:
        InvalidAddressError: with what is wrong with it.
    """
    url = text.strip()
    if len(url) > MAX_URL_CHARS:
        raise InvalidAddressError(f"The address has more than {MAX_URL_CHARS} characters.")
    if any(c.isspace() or not c.isprintable() or c in '<>"\\' for c in url):
        raise InvalidAddressError(
            "The address contains a space or a character that is not allowed."
        )
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port  # reading it checks it
    except ValueError:
        raise InvalidAddressError("This is not an address.") from None
    if parts.scheme not in ("http", "https") or not host:
        raise InvalidAddressError("The address must begin with https:// or http:// and a host.")
    if parts.username is not None or parts.password is not None:
        raise InvalidAddressError("The address must not contain a user name or a password.")
    return url


def tagged_link(landing: str, campaign: str, tag: Tag, part: Part) -> str:
    """The address of the landing page with the four tags. Its other parameters stay as they
    are written."""
    parts = urlsplit(landing)
    query = [
        piece
        for piece in parts.query.split("&")
        if piece and unquote_plus(piece.partition("=")[0]) not in _TAGS
    ]
    source = "email" if part.kind == "email" else _name(part.channel) or "other"
    values = (source, _MEDIUM[part.kind], link_name(campaign), str(tag))
    query += [f"{name}={quote(value)}" for name, value in zip(_TAGS, values, strict=True)]
    return urlunsplit(parts._replace(query="&".join(query)))


def link_name(campaign: str) -> str:
    """The name of a campaign in its links: ``utm_campaign``."""
    return _name(campaign) or "campaign"


def typed_link_name(text: str) -> str:
    """A name that a person typed, as this program writes it in links. So the words of a tool for
    links without a name, such as "(not set)", are a name like any other.

    Raises:
        ValueError: if nothing is left of it.
    """
    if not (name := _name(text)):
        raise ValueError("A name in links needs a letter or a digit.")
    return name


def _name(text: str) -> str:
    """The words of a name in small letters, joined by hyphens, in any alphabet."""
    return "-".join(re.findall(r"[^\W_]+", text.casefold()))
