"""SSRF defence and the safe fetcher (docs/SECURITY.md T4). No real network is used."""

from __future__ import annotations

import gzip
import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import httpx
import pytest

from campaign_forge.exceptions import ConfigurationError, ToolError
from campaign_forge.security.url_safety import UnsafeURLError, check_url
from campaign_forge.tools import fetch
from campaign_forge.tools.fetch import SafeFetcher
from campaign_forge.tools.html_text import html_to_text
from campaign_forge.tools.pinned import PinnedTransport
from campaign_forge.tools.sources import load_source_url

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
        "http://[fec0::1]/",
        "http://[2002:7f00:1::]/",
        "http://[64:ff9b::7f00:1]/",
        "http://[::127.0.0.1]/",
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


@pytest.mark.parametrize("host", ["2130706433", "0x7f000001", "0177.0.0.1", "127.1", "0"])
def test_a_number_is_the_address_that_it_stands_for(host: str) -> None:
    def as_the_system_reads_it(host: str, port: int) -> list[str]:
        return [socket.inet_ntoa(socket.inet_aton(host))]

    with pytest.raises(UnsafeURLError, match="non-public address"):
        check_url(f"http://{host}/", resolver=as_the_system_reads_it)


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

    monkeypatch.setattr(fetch, "MAX_PAGE_SECONDS", 0.0)
    for respect_robots in (False, True):
        with pytest.raises(ToolError, match="takes too long"):
            _fetcher(drip, respect_robots=respect_robots).get("https://site.test/")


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


def _page(answer: Callable[[], httpx.Response]) -> SafeFetcher:
    """A fetcher of a website whose start page is ``answer``. It has another page too."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return answer() if request.url.path == "/" else _html("<p>another page</p>")

    return _fetcher(handler)


@pytest.mark.parametrize("coding", ["gzip", "gzip, gzip", "deflate", "br", "x-new"])
def test_a_compressed_answer_is_not_unpacked(coding: str) -> None:
    """A page of 646 bytes, packed twice, took 900 MB before its size could be counted."""
    packed = gzip.compress(b"a" * 1_000_000)
    read = 0

    def body() -> Iterator[bytes]:
        nonlocal read
        read += 1
        yield packed

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.headers["accept-encoding"] == "identity"
        kind = {"content-type": "text/html", "content-encoding": coding}
        return httpx.Response(200, content=body(), headers=kind)

    with pytest.raises(ToolError, match="sent compressed only"):
        _fetcher(answer, respect_robots=False).get("https://site.test/")
    with pytest.raises(ToolError, match="robots.txt disallows"):
        _fetcher(answer).get("https://site.test/")
    assert read == 0


GERMAN = "<title>Gr\u00fc\u00dfe</title><p>f\u00fcr</p>"


@pytest.mark.parametrize(
    "kind,body",
    [
        ("text/html; charset=utf-8", GERMAN.encode()),
        ("text/html; charset=iso-8859-1", GERMAN.encode("latin-1")),
        ("text/html", GERMAN.encode()),
        ("text/html", GERMAN.encode("latin-1")),
        ("text/html", GERMAN.encode("utf-16")),
        ("text/html", b'<meta charset="cp1250">' + GERMAN.encode("cp1250")),
        ("text/html; charset=zlib", GERMAN.encode()),
        ("text/html; charset=idna", GERMAN.encode()),
        ("text/html; charset=undefined", GERMAN.encode()),
        ("text/html; charset=no-such-thing", b"<meta charset=hex>" + GERMAN.encode()),
    ],
)
def test_a_page_is_read_in_its_encoding(kind: str, body: bytes) -> None:
    fetcher = _page(lambda: httpx.Response(200, content=body, headers={"content-type": kind}))
    assert fetcher.fetch_text("https://site.test/")[1:] == ("Gr\u00fc\u00dfe", "f\u00fcr")


@pytest.mark.parametrize("charset", ["utf-7", "unicode_escape"])
def test_no_encoding_brings_half_an_emoji(charset: str) -> None:
    """No file could hold the run then."""
    kind = {"content-type": f"text/html; charset={charset}"}
    fetcher = _page(
        lambda: httpx.Response(200, content=b"<p>+2AA- \\ud800 end</p>", headers=kind)
    )
    assert json.dumps(fetcher.fetch_text("https://site.test/"), ensure_ascii=False).encode()


@pytest.mark.parametrize(
    "target,problem",
    [
        ("/" + "a" * 3_000, "address of over 2,000 characters"),
        ("/" + "a" * 70_000, "Could not fetch"),
        ("javascript:alert(1)", "Invalid URL"),
        ("http://[::1", "Could not fetch"),
        ("http://site.test:99999/", "Invalid URL"),
        ("http:///nowhere", "no host"),
        ("http://user@site.test/", "credentials"),
        ("http://site.test:8080/", "Port 8080"),
        ("ftp://site.test/", "Only http and https"),
    ],
)
def test_a_redirect_to_nowhere_is_an_answer(target: str, problem: str) -> None:
    fetcher = _page(lambda: httpx.Response(302, headers={"location": target}))
    with pytest.raises(ConfigurationError, match=problem):
        load_source_url("https://site.test/", fetcher)


@pytest.mark.parametrize("tail", ["\x01", "\0", "\ud800", "[" * 5, "a" * 2_000])
def test_an_address_that_is_none_is_an_answer(tail: str) -> None:
    fetcher = _page(lambda: _html("<p>x</p>"))
    for url in (f"https://site.test/{tail}", f"https://{tail}.test/", f"https://\u00e4{tail}.test"):
        try:
            load_source_url(url, fetcher)
        except ConfigurationError:
            continue
        assert "[[" in url  # the one that can be read


def test_the_rules_of_a_website_are_asked_for_again() -> None:
    """One failure kept the website out until the server was started again."""
    answers = [httpx.Response(503), httpx.Response(302, headers={"location": "http://10.0.0.1/"})]
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.path != "/robots.txt":
            return _html("<p>open</p>")
        return answers.pop(0) if answers else httpx.Response(200, text="User-agent: *\nDisallow: /")

    fetcher = _fetcher(handler)
    with pytest.raises(ToolError, match="robots.txt disallows"):
        fetcher.get("https://site.test/")
    assert fetcher.get("https://site.test/")[2] == "<p>open</p>"
    assert fetcher.get("https://site.test/")[2] == "<p>open</p>"
    page, robots = "https://site.test/", "https://site.test/robots.txt"
    assert asked == [robots, robots, page, page]  # and no redirect of it was followed
    for number in range(fetch.MAX_KNOWN_ROBOTS + 5):
        with pytest.raises(ToolError, match="robots.txt disallows"):
            fetcher.get(f"https://site{number}.test/")
    assert len(fetcher._robots) <= fetch.MAX_KNOWN_ROBOTS


def test_the_title_of_a_drawing_is_not_the_title_of_the_page() -> None:
    page = "<title>Nordlys</title><svg><title>Cart</title></svg><p>Lamps</p>"
    assert html_to_text(page) == ("Nordlys", "Lamps")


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


def test_a_server_that_never_ends_its_headers_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every byte of a header started the timeout again, so one page held a thread for days."""
    stop = threading.Event()

    def drip(listener: socket.socket) -> None:
        connection, _ = listener.accept()
        with connection:
            connection.recv(65_536)
            connection.sendall(b"HTTP/1.1 200 OK\r\n")
            while not stop.wait(0.05):
                try:
                    connection.sendall(b"X-More: a\r\n")
                except OSError:
                    return

    class ToThisComputer(httpx.HTTPTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            port = listener.getsockname()[1]
            request.url = request.url.copy_with(host="127.0.0.1", port=port)
            return super().handle_request(request)

    monkeypatch.setattr(fetch, "MAX_PAGE_SECONDS", 0.5)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        server = threading.Thread(target=drip, args=(listener,))
        server.start()
        started = time.monotonic()
        with httpx.Client(transport=ToThisComputer(), timeout=5) as client:
            fetcher = SafeFetcher(client=client, resolver=_resolver({}), respect_robots=False)
            with pytest.raises(ToolError, match="takes too long"):
                fetcher.get("http://site.test/")
        assert time.monotonic() - started < 4
        stop.set()
        server.join()
