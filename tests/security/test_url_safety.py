"""SSRF defence and the safe fetcher (docs/SECURITY.md T4). No real network is used."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import httpx
import pytest

from campaign_forge.exceptions import ToolError
from campaign_forge.security.url_safety import UnsafeURLError, check_url
from campaign_forge.tools import fetch
from campaign_forge.tools.fetch import SafeFetcher
from campaign_forge.tools.html_text import html_to_text
from campaign_forge.tools.pinned import PinnedTransport

PUBLIC = "93.184.216.34"


def _resolver(mapping: dict[str, str]) -> Callable[[str, int], list[str]]:
    return lambda host, port: [mapping.get(host, PUBLIC)]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::ffff:10.0.0.1]/",
        "http://10.1.2.3/",
        "http://192.168.0.1/",
        "http://[fc00::1]/",
        "http://0.0.0.0/",
        "http://100.64.0.1/",
        "ftp://example.com/",
        "file:///etc/passwd",
        "http://user:pw@example.com/",
        "http://example.com:8080/",
        "http:///nohost",
    ],
)
def test_unsafe_urls_are_refused(url: str) -> None:
    with pytest.raises(UnsafeURLError):
        check_url(
            url,
            resolver=lambda host, port: (
                [host.strip("[]")] if ":" in host or host[0].isdigit() else [PUBLIC]
            ),
        )


def test_hostnames_resolving_to_private_addresses_are_refused() -> None:
    with pytest.raises(UnsafeURLError, match="non-public address"):
        check_url("http://intranet.test/", resolver=_resolver({"intranet.test": "10.0.0.5"}))
    with pytest.raises(UnsafeURLError, match="did not resolve"):
        check_url("http://nothing.test/", resolver=lambda host, port: [])
    with pytest.raises(UnsafeURLError, match="Cannot resolve"):
        check_url(
            "http://broken.test/", resolver=lambda host, port: (_ for _ in ()).throw(OSError("dns"))
        )
    with pytest.raises(UnsafeURLError, match="invalid address"):
        check_url("http://odd.test/", resolver=lambda host, port: ["not-an-ip"])
    with pytest.raises(UnsafeURLError, match="Invalid URL"):
        check_url("http://example.com:99999/")
    assert check_url("https://good.test/a", resolver=_resolver({})) == "https://good.test/a"


def _fetcher(handler: Callable[[httpx.Request], httpx.Response], **kwargs: object) -> SafeFetcher:
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return SafeFetcher(client=client, resolver=_resolver(kwargs.pop("hosts", {})), **kwargs)  # type: ignore[arg-type]


def _html(body: str, status: int = 200, **headers: str) -> httpx.Response:
    return httpx.Response(
        status, text=body, headers={"content-type": "text/html; charset=utf-8", **headers}
    )


def test_fetch_extracts_title_and_text_and_honours_robots_404() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        assert request.headers["user-agent"].startswith("CampaignForge/")
        return _html(
            "<html><head><title> Bottle  Review </title><script>x()</script></head>"
            "<body><nav>menu</nav><h1>Great</h1><p>Keeps   drinks cold.</p></body></html>"
        )

    url, title, text = _fetcher(handler).fetch_text("https://site.test/page")
    assert (url, title) == ("https://site.test/page", "Bottle Review")
    assert "Keeps drinks cold." in text and "x()" not in text and "menu" not in text


def test_redirects_are_rechecked_and_capped() -> None:
    def to_private(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://internal.test/admin"})

    with pytest.raises(UnsafeURLError, match="non-public"):
        _fetcher(to_private, hosts={"internal.test": "10.0.0.9"}).get("https://site.test/")

    def loop(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "/again"})

    with pytest.raises(ToolError, match="Too many redirects"):
        _fetcher(loop, max_redirects=2).get("https://site.test/")

    def no_location(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(302)

    with pytest.raises(ToolError, match="without a location"):
        _fetcher(no_location).get("https://site.test/")


@pytest.mark.parametrize(
    "robots_status,robots_body,allowed",
    [
        (200, "User-agent: *\nDisallow: /private", False),
        (500, "", False),
        (200, "User-agent: *\nAllow: /", True),
    ],
)
def test_robots_txt_semantics(robots_status: int, robots_body: str, allowed: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(robots_status, text=robots_body)
        return _html("<p>secret page</p>")

    fetcher = _fetcher(handler)
    if allowed:
        assert fetcher.get("https://site.test/private/x")[2] == "<p>secret page</p>"
    else:
        with pytest.raises(ToolError, match="robots.txt disallows"):
            fetcher.get("https://site.test/private/x")


def test_unreachable_robots_means_no_fetching() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            raise httpx.ConnectError("down")
        return _html("<p>x</p>")

    with pytest.raises(ToolError, match="robots.txt disallows"):
        _fetcher(handler).get("https://site.test/")


def test_size_type_status_and_network_limits() -> None:
    def big(request: httpx.Request) -> httpx.Response:
        return _html("x" * 5000)

    with pytest.raises(ToolError, match="larger than 1000 bytes"):
        _fetcher(big, respect_robots=False, max_bytes=1000).get("https://site.test/")

    def binary(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\x00", headers={"content-type": "application/pdf"})

    with pytest.raises(ToolError, match="unsupported content type"):
        _fetcher(binary, respect_robots=False).get("https://site.test/")

    def missing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    with pytest.raises(ToolError, match="HTTP 404"):
        _fetcher(missing, respect_robots=False).get("https://site.test/")

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow")

    with pytest.raises(ToolError, match="Could not fetch"):
        _fetcher(down, respect_robots=False).get("https://site.test/")

    def blank(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="   ", headers={"content-type": "text/plain"})

    with pytest.raises(ToolError, match="no readable text"):
        _fetcher(blank, respect_robots=False).fetch_text("https://site.test/")

    def plain(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="\n\ta\tb \n", headers={"content-type": "text/plain"})

    _, _, text = _fetcher(plain, respect_robots=False).fetch_text("https://site.test/n.txt")
    assert text == "\ta\tb"  # an outer tab is an empty cell of a table


def test_html_to_text_handles_structure() -> None:
    title, text = html_to_text(
        "<title>T</title><style>.a{}</style><ul><li>one</li><li>two</li></ul><footer>f</footer>"
    )
    assert title == "T"
    assert text.splitlines() == ["one", "", "two"] or ("one" in text and "two" in text)
    assert ".a{}" not in text and "f" not in text.split()


def test_a_body_that_never_ends_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    def drip(request: httpx.Request) -> httpx.Response:
        return _html("a\n" * 10)

    monkeypatch.setattr(fetch, "MAX_BODY_SECONDS", 0.0)
    with pytest.raises(ToolError, match="takes too long"):
        _fetcher(drip, respect_robots=False).get("https://site.test/")
    with pytest.raises(ToolError, match="robots.txt disallows"):  # unreadable rules: no fetching
        _fetcher(drip).get("https://site.test/")


def test_only_the_start_of_a_huge_robots_txt_is_read() -> None:
    sent = 0

    def endless() -> Iterator[bytes]:
        nonlocal sent
        yield b"User-agent: *\nDisallow: /private\n"
        while True:
            sent += 1
            yield b"# more\n" * 10_000

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, content=endless())
        return _html("<p>open</p>")

    fetcher = _fetcher(handler)
    assert fetcher.get("https://site.test/open")[2] == "<p>open</p>"
    assert sent < 10
    with pytest.raises(ToolError, match="robots.txt disallows"):
        fetcher.get("https://site.test/private")


# --------------------------------------------------------------------------- #
# The connection goes to the address that was checked
# --------------------------------------------------------------------------- #
@pytest.fixture
def server() -> Iterator[tuple[int, list[tuple[str, bytes]]]]:
    """The port of a server on this computer, and the host name and body of every request."""
    got: list[tuple[str, bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append((self.headers["Host"], body))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            pass

    running = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=running.serve_forever, args=(0.02,))
    thread.start()
    yield running.server_address[1], got
    running.shutdown()
    running.server_close()
    thread.join()


def test_a_dns_answer_that_changes_after_the_check_gains_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = iter([[PUBLIC], ["127.0.0.1"], [PUBLIC], ["127.0.0.1"]])
    reached: list[httpx.Request] = []

    def connect(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        reached.append(request)
        return httpx.Response(404)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", connect)
    monkeypatch.setattr("campaign_forge.tools.fetch.getproxies", dict)
    transport = PinnedTransport(resolver=lambda host, port: next(answers))
    with httpx.Client(transport=transport) as client:
        assert client.get("https://site.test/a").status_code == 404
        with pytest.raises(UnsafeURLError, match="127.0.0.1"):
            client.get("https://site.test/a")
    (request,) = reached
    assert str(request.url) == f"https://{PUBLIC}/a"
    # The server still learns the name, and the certificate is checked for it.
    assert request.headers["host"] == request.extensions["sni_hostname"] == "site.test"

    # The fetcher uses it: its own check gets the public address, and its request not.
    with pytest.raises(UnsafeURLError, match="127.0.0.1"):
        SafeFetcher(resolver=lambda host, port: next(answers)).get("https://site.test/")
    assert len(reached) == 1


def test_the_next_address_is_tried_when_one_does_not_answer(
    server: tuple[int, list[tuple[str, bytes]]],
) -> None:
    port, got = server
    url = f"http://site.test:{port}/"

    def post(*addresses: str) -> httpx.Response:
        transport = PinnedTransport(
            resolver=lambda host, port: addresses, private_hosts=["site.test"]
        )
        with httpx.Client(transport=transport, timeout=10) as client:
            return client.post(url, content=b"text")

    assert post("::1", "127.0.0.1").status_code == 204
    assert got == [(f"site.test:{port}", b"text")]
    with pytest.raises(httpx.ConnectError):
        post("::1")
