"""Requests to a service where something is made, such as Buffer or Brevo (ADR-070).

These services cannot recognise a repeat, so what matters about a failure is whether
something may have been made. Three errors say that: :class:`NotSentError` (nothing was, try
later), :class:`RefusedError` (nothing was, a person has to change something) and
:class:`InDoubtError` (nobody knows).
"""

from __future__ import annotations

import ipaddress
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..exceptions import ConfigurationError, ServiceError
from ..security.redaction import REDACTED
from ..security.url_safety import Resolver, UnresolvedHostError, UnsafeURLError
from .pinned import PinnedTransport

#: For one step, such as to connect, and for the whole answer.
_TIMEOUT_S = 10.0
_DEADLINE_S = 20.0
_MAX_ANSWER_BYTES = 4_000_000
_MAX_SAID_CHARS = 300
_DAY_S = 86_400.0
#: Also right beside a letter, as in "IP192.0.2.17".
_IPV4 = re.compile(r"(?<![0-9])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9])")
#: Everything that an IPv6 address is written with. A parser says where one is.
_MAYBE_IPV6 = re.compile(r"[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*")
#: The longest way to write one: six groups and an IPv4 address.
_IPV6_CHARS = 45
_HIDDEN = "[address]"
#: An address of 45 characters becomes a word of 9. So what is shown comes from at most five
#: times as many characters, and an address that begins there ends 45 characters later.
_MAX_READ_CHARS = _MAX_SAID_CHARS * 5 + _IPV6_CHARS

_M = TypeVar("_M", bound=BaseModel)


class NotSentError(ServiceError):
    """Nothing was made, and the same request may succeed later.

    Attributes:
        pause_s: How long the service wants to be left alone, if it said so.
    """

    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        said: str = "",
        pause_s: float | None = None,
    ) -> None:
        self.pause_s = pause_s
        super().__init__(message, http_status=http_status, said=said)


class RefusedError(ServiceError):
    """The service said no. Nothing was made, and the same request would fail again."""


class InDoubtError(ServiceError):
    """The request left, and no answer says what became of it.

    Attributes:
        unreadable: There was an answer, and this version cannot read it. The next one would be
            the same.
    """

    unreadable = False


@dataclass(frozen=True)
class Reply:
    status: int
    #: The answer as JSON. ``None`` if it is something else.
    data: Any
    #: With names in small letters.
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class Service:
    """A service at one fixed address. Only tests give it another one."""

    name: str
    url: str
    #: The setting with its key.
    setting: str
    #: What a person can do if the key is refused, or may not do something.
    key_help: str
    allowed_help: str
    #: Refusals that have a better explanation: the status, a part of the message in small
    #: letters, and what to say.
    known: tuple[tuple[int, str, str], ...] = ()
    #: Whether to show an IP address in the words of the service, which can be the one of this
    #: server.
    shows_addresses: Callable[[], bool] = field(default=lambda: False, repr=False)
    private_hosts: frozenset[str] = frozenset()
    resolver: Resolver | None = None
    key: str = field(default="", repr=False)

    def with_key(self, key: str) -> Service:
        """The service for one account.

        Raises:
            ConfigurationError: if ``key`` cannot be one. The message does not contain it.
        """
        key = key.strip()
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ConfigurationError(f"{self.setting} has a character that no key has.")
        return replace(self, key=key)

    def hiding_addresses(self) -> Service:
        """The same service for an answer that is stored. Nobody knows who reads it later, so
        its words have no IP address in them, whoever uses the server at this moment."""
        return replace(self, shows_addresses=lambda: False)

    def request(
        self,
        method: str,
        path: str = "",
        *,
        headers: Mapping[str, str],
        params: Mapping[str, str | int] | None = None,
        body: Mapping[str, Any] | None = None,
    ) -> Reply:
        """Send one request, once. The answer has a status of success, or an error is raised.

        Raises:
            NotSentError, RefusedError, InDoubtError: see there.
        """
        transport = PinnedTransport(resolver=self.resolver, private_hosts=self.private_hosts)
        try:
            with (
                httpx.Client(transport=transport, timeout=_TIMEOUT_S) as client,
                client.stream(
                    method,
                    self.url + path,
                    headers={
                        **headers,
                        "User-Agent": "CampaignForge",
                        "Accept": "application/json",
                    },
                    params=params,
                    json=body,
                ) as response,
            ):
                reply = Reply(
                    response.status_code,
                    self._json(response),
                    {name.lower(): value for name, value in response.headers.items()},
                )
        except UnresolvedHostError:
            raise NotSentError(f"{self.name} was not found. Is this computer online?") from None
        except UnsafeURLError:
            raise RefusedError(
                f"The address of {self.name} leads into a private network from here, so nothing "
                "was sent."
            ) from None
        # Without a connection nothing was sent. The text of an error can hold an address.
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise NotSentError(f"No connection to {self.name} ({type(exc).__name__}).") from None
        except httpx.TimeoutException:
            raise InDoubtError(f"{self.name} did not answer in time.") from None
        except (httpx.HTTPError, httpx.StreamError) as exc:
            raise InDoubtError(
                f"The connection to {self.name} broke ({type(exc).__name__})."
            ) from None
        self._check(reply)
        return reply

    def read(self, model: type[_M], data: object) -> _M:
        """
        Raises:
            InDoubtError: if the answer has another shape than the documents of the service say.
        """
        try:
            return model.model_validate(data)
        except ValidationError:
            raise self.unreadable() from None

    def _json(self, response: httpx.Response) -> Any:
        raw, end = bytearray(), time.monotonic() + _DEADLINE_S
        for chunk in response.iter_bytes():
            raw += chunk
            if len(raw) > _MAX_ANSWER_BYTES or time.monotonic() > end:
                raise httpx.ReadTimeout("the answer does not end")
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def _check(self, reply: Reply) -> None:
        status = reply.status
        if 200 <= status < 300:
            return
        words = self.says(reply.data)
        for known, part, explanation in self.known:
            if status == known and part in words.casefold():
                raise RefusedError(explanation, http_status=status, said=words)
        if status == 429:
            raise self.too_many(pause_of(reply.headers), http_status=status, words=words)
        if status == 401:
            raise self.wrong_key(http_status=status, words=words)
        if status == 403:
            raise self.not_allowed(http_status=status, words=words)
        if 400 <= status < 500 and status != 408:
            raise RefusedError(
                f"{self.name} refused it (HTTP {status}).", http_status=status, said=words
            )
        # Also a redirect: nobody follows it, and nobody knows what it stands for.
        raise InDoubtError(f"{self.name} answered HTTP {status}.", http_status=status)

    def too_many(
        self, pause_s: float | None, *, http_status: int | None = None, words: str = ""
    ) -> NotSentError:
        return NotSentError(
            f"{self.name} takes no more requests at the moment.",
            http_status=http_status,
            said=words,
            pause_s=pause_s,
        )

    def wrong_key(self, *, http_status: int | None = None, words: str = "") -> RefusedError:
        return RefusedError(
            f"{self.name} refused the key. {self.key_help}", http_status=http_status, said=words
        )

    def not_allowed(self, *, http_status: int | None = None, words: str = "") -> RefusedError:
        return RefusedError(
            f"{self.name} does not allow this. {self.allowed_help}",
            http_status=http_status,
            said=words,
        )

    def unreadable(self) -> InDoubtError:
        error = InDoubtError(f"{self.name} gave an answer that this version cannot read.")
        error.unreadable = True
        return error

    def says(self, data: Any) -> str:
        """The message in an answer, in one line and without the key. Empty if it has none.

        It is for a person and for no log.
        """
        errors = data.get("errors") if isinstance(data, dict) else None
        first = errors[0] if isinstance(errors, list) and errors else data
        text = first.get("message") if isinstance(first, dict) else None
        if not isinstance(text, str):
            return ""
        if self.key:
            text = text.replace(self.key, REDACTED)
        words = shown_words(text, addresses=self.shows_addresses())
        return f"{self.name} says: {words}" if words else ""


def pause_of(headers: Mapping[str, str]) -> float | None:
    """The pause in seconds that an answer asks for."""
    if (seconds := _positive(headers.get("retry-after"))) is not None:
        return seconds
    # Of Brevo. Its documents do not name the unit, so only what can be a pause counts.
    reset = _positive(headers.get("x-sib-ratelimit-reset"))
    return reset if reset is not None and reset <= _DAY_S else None


def shown_words(text: str, *, addresses: bool = False) -> str:
    """The words of a service in one line, and not in a long one.

    ``addresses``: with the IP addresses in them, which can be the one of this server.
    """
    words = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    if not addresses:
        words = without_addresses(words[:_MAX_READ_CHARS])
    return f"{words[:_MAX_SAID_CHARS]}..." if len(words) > _MAX_SAID_CHARS else words


def without_addresses(text: str) -> str:
    """``text`` with ``[address]`` in the place of every IP address."""
    return _IPV4.sub(_HIDDEN, _MAYBE_IPV6.sub(_without_ipv6, text))


def _without_ipv6(found: re.Match[str]) -> str:
    """The parser is asked from every place and for every length, because a colon, a point or
    a word can stand right before or after an address. A time is none, and stays."""
    run = found[0]
    if run.count(":") < 2:
        return run
    kept, start = [], 0
    while start < len(run):
        for end in range(min(len(run), start + _IPV6_CHARS), start + 1, -1):
            if _is_ipv6(run[start:end]):
                kept.append(_HIDDEN)
                start = end
                break
        else:
            kept.append(run[start])
            start += 1
    return "".join(kept)


def _is_ipv6(text: str) -> bool:
    try:
        ipaddress.IPv6Address(text)
    except ValueError:
        return False
    return True


def _positive(text: str | None) -> float | None:
    try:
        number = float(text or "")
    except ValueError:
        return None
    return number if 0 < number < float("inf") else None
