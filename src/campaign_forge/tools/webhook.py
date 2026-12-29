"""One signed message to a webhook, as the Standard Webhooks specification describes it.

https://www.standardwebhooks.com: libraries for most languages check these signatures.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
from collections.abc import Collection
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from ..exceptions import ConfigurationError
from ..security.url_safety import Resolver, UnresolvedHostError, UnsafeURLError
from .pinned import PinnedTransport

_SECRET_PREFIX = "whsec_"
_THIS_COMPUTER = frozenset({"localhost", "127.0.0.1", "::1"})
_TIMEOUT_S = 10.0
#: Errors that are worth another attempt; every 5xx is one too.
_TEMPORARY = frozenset({408, 425, 429})


@dataclass(frozen=True)
class Answer:
    """What became of one attempt."""

    http_status: int | None = None
    #: Empty if the receiver took the message.
    error: str = ""
    #: Another attempt may succeed without a change by a person.
    temporary: bool = False


@dataclass(frozen=True)
class Webhook:
    """A receiver: where it is, and the key that signs what it gets."""

    url: str = field(repr=False)
    key: bytes = field(repr=False)
    #: Hosts that may have a private address.
    private_hosts: frozenset[str] = frozenset()
    resolver: Resolver | None = None

    @classmethod
    def configured(cls, url: str, secret: str, private_hosts: Collection[str] = ()) -> Webhook:
        """
        Raises:
            ConfigurationError: if a value cannot be used. The message contains none of them.
        """
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").rstrip(".")
            _ = parts.port
        except ValueError:
            raise ConfigurationError("CF_WEBHOOK_URL is not an address.") from None
        # On the way inside one computer nobody else can read the message.
        plain = parts.scheme == "http" and host in _THIS_COMPUTER
        if not host or not (parts.scheme == "https" or plain):
            raise ConfigurationError(
                "CF_WEBHOOK_URL must start with https://. Only a receiver on this computer "
                "can use http://, with the host localhost."
            )
        if parts.username or parts.password:
            raise ConfigurationError("CF_WEBHOOK_URL must not contain a user name or a password.")
        return cls(url, _key(secret), frozenset(private_hosts))

    @property
    def host(self) -> str:
        """The part of the address that may be shown."""
        return urlsplit(self.url).hostname or ""

    def send(self, message_id: str, timestamp: int, body: bytes) -> Answer:
        """Send ``body`` once. It never raises for a problem on the way or at the receiver."""
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "CampaignForge-Webhook",
            "webhook-id": message_id,
            "webhook-timestamp": str(timestamp),
            "webhook-signature": sign(self.key, message_id, timestamp, body),
        }
        transport = PinnedTransport(resolver=self.resolver, private_hosts=self.private_hosts)
        try:
            with (
                httpx.Client(transport=transport, timeout=_TIMEOUT_S) as client,
                # Only the status counts, so the rest of the answer is not read.
                client.stream("POST", self.url, content=body, headers=headers) as response,
            ):
                return _answer(response.status_code)
        except UnresolvedHostError:
            return Answer(error=f"{self.host} was not found.", temporary=True)
        except UnsafeURLError:
            return Answer(
                error=f"{self.host} has a private address or an unusual port. If that is right, "
                "add the host to CF_WEBHOOK_PRIVATE_HOSTS."
            )
        except httpx.TimeoutException:
            return Answer(error=f"No answer within {_TIMEOUT_S:.0f} seconds.", temporary=True)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            # Not the text of the error: it may have the address in it.
            return Answer(error=f"No connection ({type(exc).__name__}).", temporary=True)


def sign(key: bytes, message_id: str, timestamp: int, body: bytes) -> str:
    """HMAC-SHA256 over the id, the time in seconds and the body, in this order."""
    content = f"{message_id}.{timestamp}.".encode() + body
    return "v1," + base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()


def _key(secret: str) -> bytes:
    try:
        key = base64.b64decode(secret.removeprefix(_SECRET_PREFIX), validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if not secret.startswith(_SECRET_PREFIX) or not 24 <= len(key) <= 64:
        raise ConfigurationError(
            f"CF_WEBHOOK_SECRET must be {_SECRET_PREFIX} and 24 to 64 random bytes in base64. "
            "docs/WEBHOOK.md has a command that makes one."
        )
    return key


def _answer(status: int) -> Answer:
    if 200 <= status < 300:
        return Answer(status)
    if 300 <= status < 400:
        return Answer(
            status,
            "The receiver sent it to another address, which is not followed. Is the setting right?",
        )
    return Answer(
        status, f"The receiver answered HTTP {status}.", status >= 500 or status in _TEMPORARY
    )
