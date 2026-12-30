"""``/api/v2``: the strategy of a campaign, the settings page, and signing out everywhere."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.config import Settings
from campaign_forge.domain import Scope
from campaign_forge.services import LoginLinks, Platform, SessionService
from campaign_forge.storage import Database, SessionStore
from campaign_forge.ui.views import EXAMPLE_BRIEF

ALPHA = "key-alpha-0123456789"
BETA = "key-beta-0123456789"
A = {"X-API-Key": ALPHA}
B = {"X-API-Key": BETA}
WEB = {"X-CF-Client": "web"}
MINE = scope_for(ALPHA)
BRIEF = {**json.loads(EXAMPLE_BRIEF.model_dump_json()), "channels": ["instagram", "email"]}


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "provider": "fake",
        "memory_db": tmp_path / "memory.db",
        "runs_dir": tmp_path / "runs",
        "api_keys": f"{ALPHA},{BETA}",
        "api_rate_limit": 1000,
        **overrides,
    }
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with TestClient(create_app(platform.settings, platform=platform)) as client:
        yield client


def _get(client: TestClient, url: str) -> Any:
    answer = client.get(f"/api/v2{url}", headers=A)
    assert answer.status_code == 200, answer.text
    return answer.json()


# --------------------------------------------------------------------------- #
# Strategy
# --------------------------------------------------------------------------- #
def _campaign(client: TestClient, workflow: str = "full-campaign") -> str:
    body = {"name": "Summer", "workflow": workflow, "brief": BRIEF}
    answer = client.post("/api/v2/campaigns", json=body, headers=A)
    assert answer.status_code == 201, answer.text
    return str(answer.json()["id"])


def _generate(
    client: TestClient, platform: Platform, campaign_id: str, *, fresh: bool = True
) -> str:
    """The id of a new run. ``fresh``: it takes nothing over from earlier ones."""
    url = f"/api/v2/campaigns/{campaign_id}"
    revision = client.get(url, headers=A).json()["revision"]
    body = {"revision": revision, "fresh": fresh}
    answer = client.post(f"{url}/generate", json=body, headers=A)
    assert answer.status_code == 202, answer.text
    assert platform.runs.wait(30)
    return str(client.get(url, headers=A).json()["run"]["id"])


def _change(client: TestClient, campaign_id: str, **brief: Any) -> None:
    url = f"/api/v2/campaigns/{campaign_id}"
    revision = client.get(url, headers=A).json()["revision"]
    changed = {"revision": revision, "brief": {**BRIEF, **brief}}
    assert client.patch(url, json=changed, headers=A).status_code == 200


def _strategy(client: TestClient, campaign_id: str) -> dict[str, Any]:
    return dict(_get(client, f"/campaigns/{campaign_id}/strategy"))


def test_the_strategy_comes_from_the_last_run(client: TestClient, platform: Platform) -> None:
    campaign = _campaign(client)
    empty = _strategy(client, campaign)
    assert empty == {"run": None, "parts": [], "lost": 0, "has_run": False, "plan": None}

    run_id = _generate(client, platform, campaign)
    found = _strategy(client, campaign)
    assert found["run"]["id"] == run_id and found["run"]["simulated"]
    assert found["run"]["newest"] and not found["run"]["outdated"] and found["lost"] == 0
    titles = [part["title"] for part in found["parts"]]
    assert titles == ["Audience research", "Market research", "Positioning"]
    audience = found["parts"][0]
    assert {c["basis"] for c in audience["claims"]} == {
        "user_provided",
        "external_source",
        "model_assumption",
    }
    sources = {source["id"] for source in audience["sources"]}
    assert all(set(c["source_ids"]) <= sources for c in audience["claims"])
    assert "<h3>" in audience["html"] and not audience["edited"]
    assert "(external source: 1" in audience["html"] and "ev-" not in audience["html"]
    assert found["plan"]["version"] == 1 and "Objectives" in found["plan"]["html"]


def test_changes_of_one_text_are_no_newer_research(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = _campaign(client, "email-sequence")
    run_id = _generate(client, platform, campaign)
    monkeypatch.setattr("campaign_forge.services.strategy._MAX_RUNS", 1)
    email = next(
        c for c in _get(client, f"/campaigns/{campaign}")["content"] if c["name"] == "email"
    )
    body = {"base_version": 1, "instruction": "Shorter"}
    url = f"/api/v2/campaigns/{campaign}/content/{email['id']}/refine"
    assert client.post(url, json=body, headers=A).status_code == 202
    assert platform.runs.wait(30)
    assert _get(client, f"/campaigns/{campaign}")["run"]["id"] != run_id
    found = _strategy(client, campaign)
    assert (found["run"]["id"], found["run"]["newest"], found["lost"]) == (run_id, True, 0)


def test_the_strategy_says_that_it_answers_an_older_brief(
    client: TestClient, platform: Platform
) -> None:
    campaign = _campaign(client)
    _generate(client, platform, campaign)
    _change(client, campaign, goal="Something else")
    found = _strategy(client, campaign)
    assert found["run"]["outdated"] and found["plan"]["outdated"]
    assert (found["run"]["outdated_by"], found["plan"]["outdated_by"]) == (["brief"], ["brief"])
    _generate(client, platform, campaign)
    found = _strategy(client, campaign)
    assert not found["run"]["outdated"] and found["run"]["outdated_by"] == []
    # No research reads the tone, and the plan of the next run takes all of it over.
    _change(client, campaign, goal="Something else", tone="Dry")
    assert not _strategy(client, campaign)["run"]["outdated"]


def test_a_changed_brand_leaves_the_strategy_as_it_is(
    client: TestClient, platform: Platform
) -> None:
    """The texts have to follow the rules of a brand. No research reads them."""
    campaign = _campaign(client)
    _generate(client, platform, campaign)
    brand = client.post("/api/v2/brands", json={"name": "EcoSip", "voice": "Plain"}, headers=A)
    assert brand.status_code == 201, brand.text
    url = f"/api/v2/campaigns/{campaign}"
    body = {"revision": 1, "brand_id": brand.json()["id"]}
    changed = client.patch(url, json=body, headers=A).json()
    assert {item["name"] for item in changed["content"] if item["outdated"]} >= {"copy", "ads"}
    found = _strategy(client, campaign)
    assert not found["run"]["outdated"] and not found["plan"]["outdated"]


def test_an_option_of_the_brief_makes_older_only_what_depends_on_it(
    client: TestClient, platform: Platform
) -> None:
    campaign = _campaign(client)
    _generate(client, platform, campaign)
    # Research and plan are in English in every campaign.
    _change(client, campaign, language="it")
    found = _strategy(client, campaign)
    assert not found["run"]["outdated"] and not found["plan"]["outdated"]
    # Only the plan divides a budget, and the positioning is built on the key messages.
    _change(client, campaign, budget={"amount": 5000, "currency": "EUR"})
    found = _strategy(client, campaign)
    assert not found["run"]["outdated"] and found["plan"]["outdated"]
    _change(client, campaign, key_messages=["Free returns for 30 days"])
    assert _strategy(client, campaign)["run"]["outdated"]


def test_a_finding_names_the_run_that_made_it(client: TestClient, platform: Platform) -> None:
    campaign = _campaign(client)
    first = _generate(client, platform, campaign)
    (own, *_) = _strategy(client, campaign)["parts"]
    assert (own["made_by"]["id"], own["taken_over"]) == (first, False)
    _change(client, campaign, tone="Dry")
    second = _generate(client, platform, campaign, fresh=False)
    _change(client, campaign, tone="Warm")
    third = _generate(client, platform, campaign, fresh=False)

    found = _strategy(client, campaign)
    assert found["run"]["id"] == third and found["run"]["newest"]
    assert [part["taken_over"] for part in found["parts"]] == [True] * 3
    # Not the second run, which had it from the first.
    assert {part["made_by"]["id"] for part in found["parts"]} == {first} != {second}
    assert {part["made_by"]["started_at"] for part in found["parts"]} == {
        own["made_by"]["started_at"]
    }
    assert found["parts"][0]["html"] == own["html"]


def test_a_deleted_record_is_named_and_an_older_run_still_answers(
    client: TestClient, platform: Platform, tmp_path: Path
) -> None:
    campaign = _campaign(client)
    first = _generate(client, platform, campaign)
    second = _generate(client, platform, campaign)
    assert _strategy(client, campaign)["run"]["id"] == second
    platform.engine.store.delete(second, MINE)
    found = _strategy(client, campaign)
    assert (found["run"]["id"], found["run"]["newest"], found["lost"]) == (first, False, 1)

    (path,) = (tmp_path / "runs").rglob(f"{first}.json")
    path.write_text("damaged", encoding="utf-8")
    gone = _strategy(client, campaign)
    assert (gone["run"], gone["parts"], gone["lost"]) == (None, [], 2)
    assert gone["has_run"] and gone["plan"]["html"]  # the plan is a text of the campaign


def test_a_run_that_never_started_is_not_a_lost_one(client: TestClient, platform: Platform) -> None:
    campaign = _campaign(client)

    def refuse(*args: object, **kwargs: object) -> None:
        raise RuntimeError("no start")

    start = platform.engine.start
    platform.engine.start = refuse  # type: ignore[method-assign, assignment]
    _generate(client, platform, campaign)
    platform.engine.start = start  # type: ignore[method-assign]
    found = _strategy(client, campaign)
    assert (found["run"], found["lost"], found["has_run"]) == (None, 0, True)


def test_an_edited_part_says_so(client: TestClient, platform: Platform) -> None:
    campaign = _campaign(client)
    run_id = _generate(client, platform, campaign)
    record = platform.engine.get(run_id, scope=MINE)
    state = record.steps["positioning"]
    artifact = record.artifacts[state.artifact_id or ""]
    by_hand = artifact.produced_by.model_copy(update={"agent_id": "human"})
    record.artifacts[artifact.id] = artifact.model_copy(update={"produced_by": by_hand})
    platform.engine.store.save(record)
    edited = {part["title"]: part["edited"] for part in _strategy(client, campaign)["parts"]}
    assert edited == {"Audience research": False, "Market research": False, "Positioning": True}


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
SECRETS = {
    "groq_api_key": "gsk_not-a-real-groq-key-1",
    "gemini_api_key": "gemini-not-a-real-key-22",
    "tavily_api_key": "tavily-not-a-real-key-33",
    "buffer_api_key": "buffer-not-a-real-key-44",
}


def _shown(tmp_path: Path, scope: Scope = MINE, **overrides: Any) -> tuple[dict[str, Any], str]:
    platform = Platform(_settings(tmp_path, **overrides))
    links = LoginLinks()
    try:
        app = create_app(platform.settings, platform=platform, links=links)
        with TestClient(app) as client:
            headers = A
            if scope == Scope.local():
                token = links.issue(scope)
                client.post("/api/v2/session", headers={**WEB, "X-CF-Login-Token": token})
                headers = {}
            answer = client.get("/api/v2/settings", headers=headers)
            assert answer.status_code == 200, answer.text
            return dict(answer.json()), answer.text
    finally:
        platform.close()


def test_the_settings_say_what_is_used_and_never_show_a_key(tmp_path: Path) -> None:
    shown, text = _shown(
        tmp_path,
        provider="gemini",
        fallback_providers="groq,mistral,openai,gemini,unknown",
        agent_overrides={"copywriter": {"model": "my-model"}},
        **SECRETS,
    )
    assert shown["provider"]["display_name"] == "Google Gemini"
    assert shown["provider"]["ready"] and "Google" in shown["provider"]["data_use_notice"]
    fallbacks = [(f["name"], f["ready"], f["refused"]) for f in shown["fallbacks"]]
    assert fallbacks == [
        ("groq", True, False),
        ("mistral", False, False),
        ("openai", False, True),
    ]
    models = {use["model"]: use for use in shown["models"]}
    assert models["my-model"]["agents"] == ["Copywriter", "Copywriter (v1)"]
    assert "gemini-3.5-flash-lite" in models and "gemini-3.1-flash-lite" in models
    assert {use["provider"] for use in models.values()} == {"gemini"}
    # It is in no workflow, but it uses the same models.
    assert any("Campaign assistant" in use["agents"] for use in models.values())
    keys = {key["setting"]: key["is_set"] for key in shown["keys"]}
    assert keys == {
        "GROQ_API_KEY": True,
        "GEMINI_API_KEY": True,
        "MISTRAL_API_KEY": False,
        "CLOUDFLARE_API_TOKEN": False,
        "OPENAI_API_KEY": False,
        "TAVILY_API_KEY": True,
        "CF_API_KEYS": True,
        "CF_WEBHOOK_SECRET": False,
        "CF_BUFFER_API_KEY": True,
        "CF_BREVO_API_KEY": False,
    }
    for secret in (*SECRETS.values(), ALPHA, BETA):
        assert secret not in text and secret[-6:] not in text and secret[4:12] not in text
    assert shown["call_limits"]["max_retries"] == 4
    assert shown["server_limits"]["requests_per_minute"] == 1000
    assert shown["server_limits"]["browser_requests_per_minute"] == 5000
    full = next(b for b in shown["budgets"] if b["workflow"] == "Full campaign")
    assert full["max_llm_calls"] > 0 and full["max_total_tokens"] > 0
    assert shown["problems"] == [] and shown["free_only"]


def test_only_the_local_user_sees_where_the_data_is(tmp_path: Path) -> None:
    shown, text = _shown(tmp_path)
    assert shown["location"] is None and "memory.db" not in text
    local, _ = _shown(tmp_path, Scope.local())
    assert Path(local["location"]["database"]) == (tmp_path / "memory.db").resolve()
    assert Path(local["location"]["runs"]) == (tmp_path / "runs").resolve()
    assert Path(local["location"]["env_file"]).name == ".env"


def test_the_offline_demo_has_no_fallback(tmp_path: Path) -> None:
    shown, _ = _shown(tmp_path, fallback_providers="groq", groq_api_key=SECRETS["groq_api_key"])
    assert shown["simulated"] and shown["provider"]["ready"] and shown["fallbacks"] == []
    assert [use["model"] for use in shown["models"]] == ["fake-model"]
    assert shown["research_tools"] == ["offline_search"]


def test_what_keeps_an_agent_from_a_model_is_named(tmp_path: Path) -> None:
    overrides = {"copywriter": {"provider": "mistral"}, "blog_writer": {"provider": "openai"}}
    shown, _ = _shown(tmp_path, provider="groq", agent_overrides=overrides)
    refused, no_model = sorted(shown["problems"])[1], sorted(shown["problems"])[0]
    assert "CF_PROVIDER_MODELS" in no_model and "CF_FREE_ONLY" in refused
    assert "Copywriter" not in [name for use in shown["models"] for name in use["agents"]]


def test_a_provider_without_a_model_is_named_and_not_given_one_of_another(tmp_path: Path) -> None:
    chosen = {"provider": "mistral", "fallback_providers": "groq,cloudflare"}
    shown, text = _shown(tmp_path, **chosen)
    assert shown["models"] == [] and "qwen" not in text
    (problem,) = shown["problems"]
    assert "'mistral'. Set CF_PROVIDER_MODELS" in problem
    assert not shown["provider"]["has_model"]
    assert [f["has_model"] for f in shown["fallbacks"]] == [True, False]
    named = _shown(tmp_path, **chosen, provider_models={"mistral": "small-1"})[0]
    assert named["provider"]["has_model"] and named["problems"] == []


@pytest.mark.parametrize("provider", ["groq", "gemini"])
def test_the_critic_has_the_models_that_it_uses_in_a_run(tmp_path: Path, provider: str) -> None:
    shown, _ = _shown(tmp_path, provider=provider)
    agents = {use["model"]: use["agents"] for use in shown["models"]}
    writer = next(model for model, names in agents.items() if "Copywriter" in names)
    (judge,) = set(agents) - {writer}
    assert "Critic" in agents[judge] and "Copywriter" not in agents[judge]
    one, _ = _shown(tmp_path, provider=provider, model="only-one")
    assert [use["model"] for use in one["models"]] == ["only-one"]


def test_an_endpoint_of_the_user_and_cloudflare_need_their_credentials(tmp_path: Path) -> None:
    address = "https://user:hunter2-secret@llm.example/v1"
    custom, text = _shown(tmp_path, provider=None, base_url=address, free_only=False, model="m")
    assert custom["provider"]["display_name"] == "Custom endpoint (llm.example)"
    assert not custom["provider"]["ready"] and "hunter2" not in text
    token = {"cloudflare_api_token": "cf-token-0123456789", "provider": "cloudflare"}
    assert not _shown(tmp_path, **token)[0]["provider"]["ready"]
    complete = _shown(tmp_path, cloudflare_account_id="account-1", **token)[0]
    assert complete["provider"]["ready"]


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #
def _sign_in(client: TestClient, key: dict[str, str]) -> dict[str, str]:
    answer = client.post("/api/v2/session", headers=key)
    assert answer.status_code == 200
    token = answer.cookies["cf_session"]
    client.cookies.clear()
    return {"Cookie": f"cf_session={token}", **WEB}


def test_signing_out_everywhere_ends_only_the_own_sessions(client: TestClient) -> None:
    first, second, other = _sign_in(client, A), _sign_in(client, A), _sign_in(client, B)
    listed = client.get("/api/v2/sessions", headers=first).json()
    assert [session["current"] for session in listed] == [False, True]
    assert set(listed[0]) == {"started_at", "expires_at", "current"}  # no token, no hash
    assert [s["current"] for s in client.get("/api/v2/sessions", headers=A).json()] == [False] * 2

    answer = client.delete("/api/v2/sessions", headers=second)
    assert answer.status_code == 204 and 'cf_session=""' in answer.headers["set-cookie"]
    for headers in (first, second):
        assert client.get("/api/v2/session", headers=headers).status_code == 401
    assert client.get("/api/v2/session", headers=other).status_code == 200
    assert _get(client, "/sessions") == []


def test_sessions_of_the_same_moment_are_listed_last_one_first(tmp_path: Path) -> None:
    """The clock of Windows can give two sign-ins the same time."""
    now = datetime(2026, 7, 1, tzinfo=timezone.utc)
    database = Database(tmp_path / "sessions.db")
    try:
        service = SessionService(SessionStore(database), clock=lambda: now)
        tokens = [service.open(MINE)[0] for _ in range(4)]
        for place, token in enumerate(reversed(tokens)):
            listed = service.open_sessions(MINE, token=token)
            assert [session.current for session in listed].index(True) == place
    finally:
        database.close()


def test_a_session_that_ended_is_not_listed(tmp_path: Path) -> None:
    now = datetime(2026, 7, 1, tzinfo=timezone.utc)
    database = Database(tmp_path / "sessions.db")
    try:
        service = SessionService(SessionStore(database), clock=lambda: now)
        service.open(MINE)
        assert len(service.open_sessions(MINE)) == 1
        now += timedelta(days=8)
        assert service.open_sessions(MINE) == []
    finally:
        database.close()
