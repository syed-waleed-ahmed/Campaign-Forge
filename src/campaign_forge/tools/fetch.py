"""A guarded HTTP fetcher for **user-supplied** URLs (never model-proposed ones).

Every request is defended:

* **SSRF:** the URL safety check runs on the first URL **and on every redirect
  target**, the connection goes to an address that was checked, and the number of
  redirects is capped.
* **robots.txt** is honoured, following RFC 9309: 4xx means no restrictions;
  5xx or an unreachable server means fetch nothing.
* **Bounded responses:** a timeout for each read and one for the whole page, a byte cap
  enforced while streaming, and a content-type allowlist. Compressed answers are neither
  asked for nor read: a few hundred bytes can unpack to gigabytes.
* **No credentials:** cookies and auth headers are never sent.
"""

from __future__ import annotations

import contextlib
import re
import socket
import threading
import time
from collections.abc import Iterator, Mapping
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit
from urllib.request import getproxies
from urllib.robotparser import RobotFileParser

import httpx

from ..domain.sources import trim
from ..exceptions import ToolError
from ..loaders import decode_text
from ..security.url_safety import Resolver, UnsafeURLError, check_url
from .html_text import html_to_text
from .pinned import PinnedTransport

USER_AGENT = "CampaignForge/2.0 (+https://github.com/syed-waleed-ahmed/Campaign-Forge)"
ROBOTS_AGENT = "CampaignForge"
ALLOWED_CONTENT_TYPES = frozenset(
    {"text/html", "application/xhtml+xml", "text/plain", "text/markdown", "application/json"}
)
DEFAULT_MAX_BYTES = 1_000_000
#: For a page with its redirects and its robots.txt. A server that sends a byte now and then
#: must not hold a worker for hours, and the timeout of a read starts again with every byte.
MAX_PAGE_SECONDS = 60.0
#: The address of a page is kept with it.
MAX_URL_CHARS = 2_000
#: How much of a robots.txt is read. RFC 9309 asks for at least 500 KiB.
MAX_ROBOTS_BYTES = 512_000
#: How long the rules of a website are used again. RFC 9309 allows a day.
ROBOTS_SECONDS = 3_600.0
MAX_KNOWN_ROBOTS = 100
_HEADERS = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
_META_CHARSET = re.compile(rb"""<meta[^>]{0,200}charset=["']?([A-Za-z0-9_-]+)""", re.IGNORECASE)


class PageReader(Protocol):
    """What can read a page: :class:`SafeFetcher`, or the offline demo."""

    def fetch_text(self, url: str) -> tuple[str, str, str]:
        """Return ``(final_url, title, readable_text)``, or raise :class:`ToolError`."""


class SafeFetcher:
    """Fetch public pages under the rules above. Thread-safe."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        resolver: Resolver | None = None,
        timeout: float = 10.0,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_redirects: int = 3,
        respect_robots: bool = True,
    ) -> None:
        # A proxy resolves the names itself, so there the check of the URL has to be enough.
        transport = None if getproxies() else PinnedTransport(resolver=resolver)
        self._client = client or httpx.Client(
            timeout=timeout, follow_redirects=False, transport=transport
        )
        self._resolver = resolver
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._respect_robots = respect_robots
        self._robots: dict[str, tuple[float, RobotFileParser | None]] = {}
        self._lock = threading.Lock()

    def get(self, url: str) -> tuple[str, str, str]:
        """Return ``(final_url, content_type, text)`` for a public URL.

        Raises:
            ToolError: (including ``UnsafeURLError``) if the URL may not be fetched
                or the response breaks a limit.
        """
        try:
            with _Deadline(MAX_PAGE_SECONDS) as deadline:
                return self._follow(url, deadline)
        except (httpx.InvalidURL, ValueError) as exc:  # also in the address of a redirect
            raise UnsafeURLError(f"Invalid URL: {exc}") from exc

    def _follow(self, url: str, deadline: _Deadline) -> tuple[str, str, str]:
        current = url
        for _ in range(self._max_redirects + 1):
            if len(current) > MAX_URL_CHARS:
                raise ToolError(f"{url} has an address of over {MAX_URL_CHARS:,} characters.")
            check_url(current, resolver=self._resolver)
            if self._respect_robots and not self._robots_allow(current, deadline):
                raise ToolError(f"robots.txt disallows fetching {current}.")
            with self._answer(current, deadline) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise ToolError(f"Redirect without a location from {current}.")
                    current = urljoin(current, location)
                    continue
                if response.status_code >= 400:
                    raise ToolError(f"{current} returned HTTP {response.status_code}.")
                content_type = (
                    response.headers.get("content-type", "").split(";")[0].strip().lower()
                )
                if content_type not in ALLOWED_CONTENT_TYPES:
                    raise ToolError(f"{current} has unsupported content type {content_type!r}.")
                body = _read(response, self._max_bytes, deadline)
                if len(body) > self._max_bytes:
                    raise ToolError(f"{current} is larger than {self._max_bytes} bytes.")
                return current, content_type, _text(response.charset_encoding, body)
        raise ToolError(f"Too many redirects starting from {url}.")

    @contextlib.contextmanager
    def _answer(self, url: str, deadline: _Deadline) -> Iterator[httpx.Response]:
        """The start of the answer to one request.

        Raises:
            ToolError: if there is none, or if it is compressed.
        """
        try:
            with self._client.stream(
                "GET", url, headers=_HEADERS, extensions={"trace": deadline.trace}
            ) as response:
                packed = response.headers.get("content-encoding", "identity")
                if packed.strip().lower() != "identity" and response.is_success:
                    raise ToolError(f"{url} is sent compressed only, which is not read.")
                yield response
        except httpx.HTTPError as exc:
            deadline.check(url)
            raise ToolError(f"Could not fetch {url}: {type(exc).__name__}.") from exc

    def fetch_text(self, url: str) -> tuple[str, str, str]:
        """Return ``(final_url, title, readable_text)``."""
        final_url, content_type, body = self.get(url)
        if content_type in ("text/html", "application/xhtml+xml"):
            title, text = html_to_text(body)
        else:
            title, text = "", trim(body)
        if not text:
            raise ToolError(f"{final_url} contains no readable text.")
        return final_url, title or final_url, text

    def _robots_allow(self, url: str, deadline: _Deadline) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            read_at, parser = self._robots.get(origin, (None, None))
        if read_at is None or time.monotonic() - read_at > ROBOTS_SECONDS:
            try:
                parser = self._load_robots(origin, deadline)
            except UnsafeURLError:  # the name leads to another address now
                raise
            except ToolError:  # not remembered: the website may be back in a minute
                deadline.check(url)
                return False
            with self._lock:
                if len(self._robots) >= MAX_KNOWN_ROBOTS:
                    self._robots.clear()
                self._robots[origin] = (time.monotonic(), parser)
        return True if parser is None else parser.can_fetch(ROBOTS_AGENT, url)

    def _load_robots(self, origin: str, deadline: _Deadline) -> RobotFileParser | None:
        """The rules of a website, or ``None`` if it has none.

        Raises:
            ToolError: if they cannot be read. Nothing may be fetched then.
        """
        with self._answer(f"{origin}/robots.txt", deadline) as response:
            if 400 <= response.status_code < 500:
                return None
            if response.status_code >= 500:
                raise ToolError(f"{origin}/robots.txt returned HTTP {response.status_code}.")
            body = _read(response, MAX_ROBOTS_BYTES, deadline)
        parser = RobotFileParser()
        parser.parse(body.decode("utf-8", errors="replace").splitlines())
        return parser


class _Deadline:
    """Ends the requests for a page after ``seconds``, also one whose answer never starts."""

    def __init__(self, seconds: float) -> None:
        self._end = time.monotonic() + seconds
        self._socket: socket.socket | None = None
        self._timer = threading.Timer(seconds, self._hang_up)
        self._timer.daemon = True

    def __enter__(self) -> _Deadline:
        self._timer.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._timer.cancel()

    def check(self, url: object) -> None:
        """
        Raises:
            ToolError: if the time is over.
        """
        if time.monotonic() >= self._end:
            raise ToolError(f"{url} takes too long to answer.")

    def trace(self, event: str, info: Mapping[str, Any]) -> None:
        """Called by the HTTP client at every step of a request."""
        if event in ("connection.connect_tcp.complete", "connection.start_tls.complete"):
            self._socket = info["return_value"].get_extra_info("socket")
        if event.endswith(".started"):  # also when one address of many is tried after another
            self.check("The page")

    def _hang_up(self) -> None:
        """Close the connection under the thread that reads from it.

        On Windows a thread that waits notices it with the next byte or its own timeout.
        """
        if self._socket is not None:
            with contextlib.suppress(OSError):  # it is closed already
                # Not the method of an SSLSocket, which would change it under the other thread.
                socket.socket.shutdown(self._socket, socket.SHUT_RDWR)


def _read(response: httpx.Response, limit: int, deadline: _Deadline) -> bytes:
    """The body, or its start: a little more than ``limit`` bytes if it is longer.

    Raises:
        ToolError: if the time for the page is over.
    """
    body = bytearray()
    for chunk in response.iter_bytes():
        body.extend(chunk)
        if len(body) > limit:
            return bytes(body)
        deadline.check(response.url)
    deadline.check(response.url)  # it can look complete because the connection was closed
    return bytes(body)


def _text(charset: str | None, body: bytes) -> str:
    """The page as text, in the encoding that it names itself or that its bytes look like."""
    named = _META_CHARSET.search(body[:1024])
    for name in (charset, named.group(1).decode("ascii") if named else None):
        if name is None:
            continue
        # Python also calls "zip" an encoding, and for "idna" it raises errors of its own.
        with contextlib.suppress(LookupError, UnicodeError):
            text = body.decode(name, errors="replace")
            return text.encode("utf-8", "replace").decode("utf-8")  # no half of an emoji
    return decode_text(body)
