"""The headers of every kind of answer, and what the real server passes on to the app."""

from __future__ import annotations

import json
import re
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.browser import _warn_of_proxy
from campaign_forge.api.permissions import ENDPOINTS, READ
from campaign_forge.config import Settings
from campaign_forge.services import Platform

KEY = "key-alpha-0123456789"
A = {"X-API-Key": KEY}


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": KEY,
    }
    return Settings(_env_file=None, **{**values, **overrides})  # type: ignore[call-arg]


@pytest.fixture
def app(tmp_path: Path) -> Iterator[FastAPI]:
    platform = Platform(_settings(tmp_path, api_max_body_bytes=2_000, api_rate_limit=20))
    yield create_app(platform.settings, platform=platform, web_root=_web_root(tmp_path))
    platform.close()


def _web_root(tmp_path: Path) -> Path:
    root = tmp_path / "web_dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>App</title>", encoding="utf-8")
    (root / "assets" / "app-1a2b.js").write_text("1", encoding="utf-8")
    return root


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _is_private(response: Any) -> None:
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-security-policy"].startswith("default-src 'none'; base-uri")


def test_every_answer_has_the_headers_errors_too(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(ENDPOINTS, "GET /api/v2/broken", READ)

    @app.get("/api/v2/broken")
    def broken() -> None:
        raise RuntimeError("a defect")

    session = "/api/v2/session"
    answers = {
        200: client.get("/api/v1/agents", headers=A),
        401: client.get("/api/v1/agents"),
        404: client.get("/api/v2/campaigns/cmp-none", headers=A),
        405: client.put("/health"),
        413: client.post("/api/v2/campaigns", content=b" " * 3_000, headers=A),
        422: client.post("/api/v2/campaigns", content=b"{", headers=A),
        500: client.get("/api/v2/broken", headers=A),
        201: client.post("/api/v2/campaigns", json={"name": "A", "workflow": "ad-pack"}, headers=A),
        204: client.delete(session, headers=A),
    }
    signed_in = client.post(session, headers=A)
    assert signed_in.status_code == 200 and "cf_session" in client.cookies
    answers[403] = client.delete(session)
    while answers.get(429) is None:
        limited = client.get("/api/v1/agents", headers=A)
        answers[429] = limited if limited.status_code == 429 else None
    for status, answer in answers.items():
        assert answer.status_code == status, answer.text
    for answer in (*answers.values(), signed_in, client.get("/health"), client.get("/nothing")):
        _is_private(answer)
    for answer in (
        *answers.values(),
        client.get("/"),
        client.get("/assets/app-1a2b.js"),
        client.get("/assets/none.js"),
        client.get("/docs"),
        client.get("/openapi.json"),
    ):
        assert "frame-ancestors 'none'" in answer.headers["content-security-policy"]
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert answer.headers["referrer-policy"] == "no-referrer"
        assert answer.headers["cross-origin-resource-policy"] == "same-origin"
        # Whether other sites under this name are on HTTPS too, only the proxy knows: the
        # server sends this one only if CF_API_HSTS_SECONDS asks for it.
        assert "strict-transport-security" not in answer.headers


def test_only_files_with_a_hash_in_the_name_are_kept_by_the_browser(client: TestClient) -> None:
    script = client.get("/assets/app-1a2b.js")
    assert script.headers["cache-control"] == "public, max-age=31536000, immutable"
    again = client.get("/assets/app-1a2b.js", headers={"If-None-Match": script.headers["etag"]})
    assert again.status_code == 304 and "immutable" in again.headers["cache-control"]
    # A page names the files of one build, and a file that is missing may be there tomorrow.
    assert client.get("/").headers["cache-control"] == "no-cache"
    _is_private(client.get("/assets/none.js"))


def test_no_page_may_run_a_script_that_is_written_into_it(client: TestClient) -> None:
    for path in ("/", "/docs"):
        policy = dict(
            part.strip().partition(" ")[::2]
            for part in client.get(path).headers["content-security-policy"].split(";")
        )
        assert policy["default-src"] == policy["base-uri"] == policy["form-action"] == "'none'"
        assert "unsafe" not in policy["script-src"] and "*" not in policy["script-src"]


def test_the_api_docs_load_one_exact_version_of_swagger(client: TestClient) -> None:
    page = client.get("/docs").text
    loaded = re.findall(r'<(?:script|link)[^>]*(?:src|href)="([^"]+)"([^>]*)>', page)
    assert len(loaded) == 2
    for address, attributes in loaded:
        assert re.search(r"swagger-ui-dist@\d+\.\d+\.\d+/", address)
        assert 'integrity="sha384-' in attributes and "crossorigin" in attributes
        assert address in client.get("/docs").headers["content-security-policy"]


# --------------------------------------------------------------------------- #
# The real server: what TestClient cannot show
# --------------------------------------------------------------------------- #
@contextmanager
def _served(app: FastAPI, **options: Any) -> Iterator[int]:
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error", **options)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started:
            assert thread.is_alive()
            time.sleep(0.01)
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(20)


def _raw(port: int, request: str, body: bytes = b"") -> str:
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        connection.sendall(request.replace("\n", "\r\n").encode() + body)
        answer = b""
        while chunk := connection.recv(65_536):
            answer += chunk
    return answer.decode()


def test_a_short_length_does_not_hide_a_long_body(app: FastAPI) -> None:
    """With both headers the server goes by the chunks, so the length must not count."""
    text = json.dumps({"name": "A", "workflow": "ad-pack"}).encode() + b" " * 2_500
    body = b"%x\r\n%b\r\n0\r\n\r\n" % (len(text), text)
    with _served(app) as port:
        answer = _raw(
            port,
            f"POST /api/v2/campaigns HTTP/1.1\nHost: x\nX-API-Key: {KEY}\nConnection: close\n"
            "Content-Type: application/json\nContent-Length: 40\nTransfer-Encoding: chunked\n\n",
            body,
        )
    assert answer.startswith("HTTP/1.1 413"), answer


def _sign_in(port: int, client_address: str, key: str = KEY) -> str:
    return _raw(
        port,
        f"POST /api/v2/session HTTP/1.1\nHost: x\nX-API-Key: {key}\nConnection: close\n"
        f"X-Forwarded-Proto: https\nX-Forwarded-For: {client_address}\n\n",
    )


def test_a_proxy_is_believed_only_at_the_configured_address(app: FastAPI) -> None:
    """docs/DEPLOYMENT.md: HTTPS and the client's address come from FORWARDED_ALLOW_IPS."""
    with _served(app, forwarded_allow_ips="127.0.0.0/8") as port:
        assert "; Secure" in _sign_in(port, "198.51.100.1")
        for n in range(12):  # an address that the client made up stands on the left
            answer = _sign_in(port, f"203.0.113.{n}, 198.51.100.7", key=f"wrong-{n}-0123456789")
        assert answer.startswith("HTTP/1.1 429")
        assert _sign_in(port, "198.51.100.8").startswith("HTTP/1.1 200")


def test_without_that_setting_the_clients_of_a_proxy_are_one(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    _warn_of_proxy.cache_clear()
    with (
        caplog.at_level("WARNING", logger="campaign_forge"),
        _served(app, forwarded_allow_ips="192.0.2.1") as port,
    ):
        # The cookie is safe all the same, and the log names the setting, once.
        assert "; Secure" in _sign_in(port, "198.51.100.1")
        assert "; Secure" in _sign_in(port, "198.51.100.2")
        assert caplog.text.count("127.0.0.1 is not in FORWARDED_ALLOW_IPS") == 1
        for n in range(10):
            _sign_in(port, f"198.51.100.{n}", key=f"wrong-{n}-0123456789")
        # Every client has the address of the proxy, so all of them have to wait.
        assert _sign_in(port, "198.51.100.99").startswith("HTTP/1.1 429")


def _get(port: int, path: str, *headers: str) -> str:
    lines = [f"GET {path} HTTP/1.1", "Host: x", "Connection: close", *headers]
    return _raw(port, "\n".join(lines) + "\n\n").lower()


def test_the_server_says_https_only_if_asked_and_only_over_https(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """docs/DEPLOYMENT.md: for a proxy that cannot send the header, such as Tailscale Funnel."""
    year = 31_536_000
    platform = Platform(_settings(tmp_path, api_hsts_seconds=year))
    app = create_app(platform.settings, platform=platform, web_root=_web_root(tmp_path))
    monkeypatch.setitem(ENDPOINTS, "GET /api/v2/broken", READ)

    @app.get("/api/v2/broken")
    def broken() -> None:
        raise RuntimeError("a defect")

    https = "X-Forwarded-Proto: https"
    key = f"X-API-Key: {KEY}"
    everything = ("/", "/assets/app-1a2b.js", "/api/v2/session", "/health", "/docs", "/nothing")
    try:
        with _served(app, forwarded_allow_ips="127.0.0.1") as port:
            for path in everything:  # pages, files, the API, and its errors
                assert f"\r\nstrict-transport-security: max-age={year}\r\n" in _get(
                    port, path, https
                )
                # Over HTTP a browser ignores the header, so there it would say nothing.
                assert "strict-transport-security" not in _get(port, path)
            # The answer to a defect passes no middleware, and says it all the same.
            defect = _get(port, "/api/v2/broken", https, key)
            assert defect.startswith("http/1.1 500"), defect
            assert f"\r\nstrict-transport-security: max-age={year}\r\n" in defect
            assert "strict-transport-security" not in _get(port, "/api/v2/broken", key)
        # A proxy that the server does not believe cannot say that the request came over HTTPS.
        with _served(app, forwarded_allow_ips="192.0.2.1") as port:
            assert "strict-transport-security" not in _get(port, "/", https)
    finally:
        platform.close()


def test_the_time_for_https_only_has_a_limit(tmp_path: Path) -> None:
    assert _settings(tmp_path).api_hsts_seconds == 0
    for wrong in (-1, 63_072_001):
        with pytest.raises(ValueError, match="api_hsts_seconds"):
            _settings(tmp_path, api_hsts_seconds=wrong)
