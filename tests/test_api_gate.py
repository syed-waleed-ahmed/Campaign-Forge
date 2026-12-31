"""What the API refuses before it reads a body, and how a person edits a waiting step."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.agents.schemas import MARKET_KIND
from campaign_forge.api import create_app
from campaign_forge.api.__main__ import main as api_main
from campaign_forge.api.gate import counted_as, scope_for
from campaign_forge.config import Settings
from campaign_forge.domain import Artifact, ProducedBy
from campaign_forge.exceptions import ConfigurationError, InvalidEditError
from campaign_forge.orchestration import get_template
from campaign_forge.orchestration.edits import edited_artifact
from campaign_forge.services import Platform

from .agent_helpers import EXAMPLE_BRIEF

KEY = "key-alpha-0123456789"
A = {"X-API-Key": KEY}
BRIEF = json.loads(EXAMPLE_BRIEF.model_dump_json())
CAMPAIGNS = "/api/v1/campaigns"


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": KEY,
    }
    return Settings(_env_file=None, **{**values, **overrides})  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as test_client:
        yield test_client


def _error(response: Any, status: int, kind: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()["error"]
    assert body["type"] == kind
    return body


# --------------------------------------------------------------------------- #
# Before the body
# --------------------------------------------------------------------------- #
def test_without_a_key_a_body_is_not_even_read(platform: Platform) -> None:
    app = create_app(platform.settings, platform=platform)
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        raise AssertionError("the body was read before the key was checked")

    async def send(message: Any) -> None:
        sent.append(message)

    connection = {
        "type": "http",
        "method": "POST",
        "path": CAMPAIGNS,
        "raw_path": CAMPAIGNS.encode(),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json"), (b"content-length", b"30000000")],
        "client": ("203.0.113.9", 5000),
    }
    asyncio.run(app(connection, receive, send))
    assert sent[0]["status"] == 401


def test_bad_json_without_a_key_answers_401(client: TestClient) -> None:
    headers = {"Content-Type": "application/json"}
    _error(client.post(CAMPAIGNS, content=b"{not json", headers=headers), 401, "unauthorized")
    _error(
        client.post(CAMPAIGNS, content=b"{not json", headers={**headers, **A}),
        422,
        "invalid_request",
    )


def test_a_body_over_the_limit_is_refused_with_or_without_a_length(tmp_path: Path) -> None:
    small = Platform(_settings(tmp_path, api_max_body_bytes=2_000))
    try:
        with TestClient(create_app(small.settings, platform=small)) as client:
            body = json.dumps({"brief": BRIEF, "workflow": "ad-pack"}).encode()
            headers = {**A, "Content-Type": "application/json"}
            large = body + b" " * 2_000
            declared = client.post(CAMPAIGNS, content=large, headers=headers)
            assert "2,000 bytes" in _error(declared, 413, "too_large")["message"]
            # An iterator is sent in chunks, without a Content-Length.
            chunks = [large[i : i + 500] for i in range(0, len(large), 500)]
            _error(client.post(CAMPAIGNS, content=iter(chunks), headers=headers), 413, "too_large")
            assert small.executions(scope_for(KEY)).total == 0
            fits = client.post(CAMPAIGNS, content=iter([body[:100], body[100:]]), headers=headers)
            assert fits.status_code == 202, fits.text
            assert small.runs.wait(30)
    finally:
        small.close()


def test_ten_wrong_keys_a_minute_and_the_client_has_to_wait(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    for _ in range(20):  # a request without a key is no guess
        _error(client.get("/api/v1/agents"), 401, "unauthorized")
    with caplog.at_level(logging.WARNING, logger="campaign_forge"):
        for n in range(10):
            wrong = client.get("/api/v1/agents", headers={"X-API-Key": f"guess-{n}-0123456789"})
            _error(wrong, 401, "unauthorized")
    assert "sent 10 wrong API keys" in caplog.text and "guess-" not in caplog.text
    blocked = client.get("/api/v1/agents", headers={"X-API-Key": "guess-again-0123"})
    assert "10 per minute" in _error(blocked, 429, "rate_limited")["message"]
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60
    # The right key does not help either, or guessing could go on.
    _error(client.get("/api/v1/agents", headers=A), 429, "rate_limited")
    assert client.get("/health").status_code == 200
    # Another address is not affected.
    app = client.app
    with TestClient(app, client=("198.51.100.7", 4000)) as other:  # type: ignore[arg-type]
        assert other.get("/api/v1/agents", headers=A).status_code == 200


def test_a_new_ipv6_address_for_every_guess_is_still_one_client(client: TestClient) -> None:
    """One connection has a whole /64 network of addresses, and a proxy names each of them."""

    def ask(address: str, key: str) -> Any:
        one = TestClient(client.app, client=(address, 4000))  # type: ignore[arg-type]
        return one.get("/api/v1/agents", headers={"X-API-Key": key})

    for n in range(10):
        _error(ask(f"2001:db8:aa:bb::{n + 1:x}", f"guess-{n}-0123456789"), 401, "unauthorized")
    # The eleventh address of that network has to wait, with the right key too.
    blocked = _error(ask("2001:db8:aa:bb:ffff:ffff:ffff:ffff", KEY), 429, "rate_limited")
    assert "10 per minute" in blocked["message"]
    # The network beside it is another client.
    assert ask("2001:db8:aa:bc::1", KEY).status_code == 200
    # An IPv4 address that is written as IPv6 is that IPv4 client.
    for n in range(10):
        _error(ask("::ffff:198.51.100.9", f"guess-{n}-0123456789"), 401, "unauthorized")
    _error(ask("198.51.100.9", KEY), 429, "rate_limited")
    assert ask("198.51.100.10", KEY).status_code == 200


@pytest.mark.parametrize(
    ("address", "counted"),
    [
        ("203.0.113.9", "203.0.113.9"),
        ("2001:db8:aa:bb::1", "2001:db8:aa:bb::/64"),
        ("2001:db8:aa:bb:ffff:ffff:ffff:ffff", "2001:db8:aa:bb::/64"),
        ("2001:DB8:AA:BB:0:0:0:7", "2001:db8:aa:bb::/64"),
        ("2001:db8:aa:bc::1", "2001:db8:aa:bc::/64"),
        ("::ffff:203.0.113.9", "203.0.113.9"),
        ("fe80::1%eth0", "fe80::/64"),
        ("unknown", "unknown"),  # no address at all: a socket of the system, or a test
        ("testclient", "testclient"),
    ],
)
def test_what_the_limits_count_an_address_as(address: str, counted: str) -> None:
    assert counted_as(address) == counted


def test_short_keys_are_refused_and_weak_ones_named(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    with pytest.raises(ConfigurationError, match="Key 2 in CF_API_KEYS") as refused:
        create_app(_settings(tmp_path, api_keys=f"{KEY},abc1234"))
    assert "abc1234" not in str(refused.value)
    assert not (tmp_path / "memory.db").exists()  # nothing was opened
    with caplog.at_level(logging.WARNING, logger="campaign_forge"):
        app = create_app(_settings(tmp_path, api_keys="only-12-long"))
        app.state.platform.close()
    assert "Key 1 in CF_API_KEYS has fewer than 16" in caplog.text
    assert "only-12-long" not in caplog.text

    monkeypatch.setenv("CF_API_KEYS", "x")
    with pytest.raises(SystemExit) as stopped:
        api_main([])
    assert stopped.value.code == 2 and "can be guessed" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# Edits
# --------------------------------------------------------------------------- #
def _waiting_run(client: TestClient, platform: Platform, brand: Any = None) -> tuple[str, Any]:
    gated = get_template("ad-pack").model_dump(mode="json") | {"id": "gated-ads"}
    for step in gated["steps"]:
        step["approval"] = step["id"] == "ads"
    assert client.post("/api/v1/workflows", json=gated, headers=A).status_code == 201
    body = {"brief": BRIEF} | ({"brand": brand} if brand else {})
    run = client.post("/api/v1/workflows/gated-ads/run", json=body, headers=A).json()
    assert platform.runs.wait(30)
    url = f"/api/v1/executions/{run['id']}"
    return url, client.get(url, headers=A).json()


def test_a_person_reads_edits_and_approves_over_http(
    client: TestClient, platform: Platform
) -> None:
    brand = {"name": "EcoSip", "voice": "Warm.", "banned_terms": ["cheap"]}
    url, waiting = _waiting_run(client, platform, brand)
    ads = waiting["awaiting_approval"]["ads"]
    assert ads["kind"] == "content.ads@1" and "ads" not in waiting["outputs"]
    assert ads["data"]["variants"][0]["headline"] in ads["markdown"]

    def edit(**fields: Any) -> dict[str, Any]:
        data = json.loads(json.dumps(ads["data"]))
        data["variants"][0].update(fields)
        return {"step_id": "ads", "edited_data": data}

    google = {"platform": "google ads", "headline": "A headline far over thirty characters"}
    refusals = {
        "headline": edit(**google),
        "banned term 'cheap'": edit(primary_text="A cheap thrill."),
        "variants[].headlin: unknown field": edit(headlin="A typo"),
        "variants": {"step_id": "ads", "edited_data": {}},
        "at once": {**edit(headline="Fine"), "approved": False},
    }
    for reason, body in refusals.items():
        refused = _error(client.post(f"{url}/approve", json=body, headers=A), 422, "invalid_edit")
        assert any(reason in detail for detail in refused["details"]), refused
        assert client.get(url, headers=A).json() == waiting  # still waiting, nothing changed

    accepted = client.post(f"{url}/approve", json=edit(headline="Edited by hand"), headers=A)
    assert accepted.status_code == 202
    assert platform.runs.wait(30)
    done = client.get(url, headers=A).json()
    assert done["status"] == "completed" and done["awaiting_approval"] == {}
    assert "Edited by hand" in done["outputs"]["ads"]["markdown"]


def test_an_edit_is_refused_or_kept_whole_by_the_engine(platform: Platform) -> None:
    template = get_template("full-campaign")
    record = platform.engine.start(template, {"brief": EXAMPLE_BRIEF}).record
    market = next(a for a in record.artifacts.values() if a.kind == MARKET_KIND)
    assert edited_artifact(market, market.data) is market  # nothing changed, so no edit
    data = json.loads(json.dumps(market.data))
    data["trends"][0]["statement"] = "Edited trend"
    edited = edited_artifact(market, data)
    assert edited.produced_by.agent_id == "human" and edited.evidence == market.evidence
    assert "Edited trend" in {claim.statement for claim in edited.claims}
    data["trends"][0].update(basis="external_source", evidence_ids=["ev-invented"])
    with pytest.raises(InvalidEditError, match="ev-invented"):
        edited_artifact(market, data)

    plugin = Artifact(
        kind="plugin.note@1", data={"text": "a", "n": 1}, produced_by=ProducedBy(agent_id="p")
    )
    assert edited_artifact(plugin, {"text": "b", "n": 1}).data["text"] == "b"
    for wrong in ({"text": "b"}, {"text": "b", "n": 1, "x": 2}):
        with pytest.raises(InvalidEditError):
            edited_artifact(plugin, wrong)
