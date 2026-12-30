"""Custom workflows in the database: they stay, belong to one caller, and are checked again."""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
from pydantic import SecretStr

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from campaign_forge.cli import main as cli_main
from campaign_forge.domain import Role, Scope
from campaign_forge.domain.audience import AudienceText
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.campaign_sources import SourceDraft
from campaign_forge.domain.facts import FactDraft, FactKind
from campaign_forge.domain.performance import SiteRow
from campaign_forge.exceptions import CapacityError
from campaign_forge.orchestration.definition import WorkflowDefinition
from campaign_forge.services import Platform, WorkflowCatalog
from campaign_forge.storage import (
    BrandCheckStore,
    LearningStore,
    PerformanceStore,
    WorkflowStore,
)
from campaign_forge.storage.ownership import CAMPAIGN_TABLES, TENANT_TABLES

from .test_api import _custom
from .test_api_v2 import BRIEF, A, B, _client, _error, _settings

URL = "/api/v1/workflows"


@pytest.fixture
def platform(tmp_path: Path) -> Iterator[Platform]:
    built = Platform(_settings(tmp_path))
    yield built
    built.close()


@pytest.fixture
def client(platform: Platform) -> Iterator[TestClient]:
    with _client(platform) as test_client:
        yield test_client


def _own(client: TestClient, headers: dict[str, str] = A) -> dict[str, str]:
    listed = client.get(URL, headers=headers).json()
    return {w["id"]: w["name"] for w in listed if w["source"] == "custom"}


def _damage(tmp_path: Path, workflow_id: str, **values: str) -> None:
    changes = ", ".join(f"{name} = ?" for name in values)
    with closing(sqlite3.connect(tmp_path / "memory.db")) as conn, conn:
        changed = conn.execute(
            f"UPDATE custom_workflows SET {changes} WHERE id = ?", (*values.values(), workflow_id)
        )
    assert changed.rowcount == 1


def test_a_workflow_survives_a_restart_and_runs(tmp_path: Path) -> None:
    first = Platform(_settings(tmp_path))
    with _client(first) as client:
        assert client.post(URL, json=_custom(), headers=A).status_code == 201
        renamed = {**_custom(), "name": "Leaner ads"}
        assert client.post(URL, json=renamed, headers=A).json()["name"] == "Leaner ads"
    first.close()

    second = Platform(_settings(tmp_path))
    try:
        with _client(second) as client:
            assert _own(client) == {"lean-ads": "Leaner ads"}
            stored = client.get(f"{URL}/lean-ads", headers=A).json()
            assert stored["definition"] == renamed
            run = client.post(f"{URL}/lean-ads/run", json={"brief": BRIEF}, headers=A)
            assert second.runs.wait(30)
            done = client.get(run.headers["Location"], headers=A).json()
            assert done["status"] == "completed"
    finally:
        second.close()


def test_a_workflow_is_deleted_only_by_its_owner(client: TestClient) -> None:
    client.post(URL, json=_custom(), headers=A)
    assert _own(client, B) == {}
    _error(client.delete(f"{URL}/lean-ads", headers=B), 404, "not_found")
    client.post(URL, json={**_custom(), "name": "Theirs"}, headers=B)
    assert _own(client) == {"lean-ads": "Lean ads"}
    assert client.delete(f"{URL}/lean-ads", headers=A).status_code == 204
    assert _own(client) == {} and _own(client, B) == {"lean-ads": "Theirs"}
    _error(client.delete(f"{URL}/lean-ads", headers=A), 404, "not_found")
    _error(client.delete(f"{URL}/ad-pack", headers=A), 404, "not_found")  # built in


@pytest.mark.parametrize(
    ("damage", "problem"),
    [
        ({"definition_json": "{"}, "Invalid JSON"),
        ({"definition_json": json.dumps(_custom(copy={"agent": "ghost_agent"}))}, "ghost_agent"),
        ({"id": "ad-pack"}, "a built-in workflow has this id now"),
    ],
)
def test_one_that_is_not_valid_any_more_is_named(
    client: TestClient, tmp_path: Path, damage: dict[str, str], problem: str
) -> None:
    client.post(URL, json=_custom(), headers=A)
    client.post(URL, json=_custom("other-ads"), headers=A)
    assert "X-Invalid-Workflows" not in client.get(URL, headers=A).headers
    _damage(tmp_path, "lean-ads", **damage)
    name = damage.get("id", "lean-ads")

    listed = client.get(URL, headers=A)
    assert listed.status_code == 200 and listed.headers["X-Invalid-Workflows"] == name
    assert _own(client) == {"other-ads": "Lean ads"}
    assert "X-Invalid-Workflows" not in client.get(URL, headers=B).headers
    if name == "lean-ads":
        error = _error(client.get(f"{URL}/{name}", headers=A), 422, "invalid_workflow")
        (detail,) = error["details"]
        assert detail.startswith("stored workflow 'lean-ads': ") and problem in detail
        run = client.post(f"{URL}/{name}/run", json={"brief": BRIEF}, headers=A)
        _error(run, 422, "invalid_workflow")
    assert client.delete(f"{URL}/{name}", headers=A).status_code == 204
    assert "X-Invalid-Workflows" not in client.get(URL, headers=A).headers


def test_the_number_of_workflows_is_limited(platform: Platform) -> None:
    store = WorkflowStore(platform._database)
    catalog = WorkflowCatalog(platform.engine.registry, store, limit=1)
    me, other = (Scope(org_id="o", user_id=name) for name in ("me", "other"))

    def save(scope: Scope, workflow_id: str) -> None:
        catalog.save(scope, WorkflowDefinition.model_validate(_custom(workflow_id)))

    save(me, "one")
    save(me, "one")  # replaces it
    with pytest.raises(CapacityError, match="Delete one first"):
        save(me, "two")
    save(other, "two")
    catalog.delete(me, "one")
    save(me, "two")


def test_a_secret_in_a_workflow_is_not_stored(tmp_path: Path, client: TestClient) -> None:
    secret = A["X-API-Key"]
    answer = client.post(URL, json={**_custom(), "description": f"Uses {secret}"}, headers=A)
    assert answer.json()["description"] == "Uses [REDACTED]"
    with closing(sqlite3.connect(tmp_path / "memory.db")) as conn:
        ((text,),) = conn.execute("SELECT definition_json FROM custom_workflows")
    assert secret not in text


def test_forget_leaves_nothing_of_the_user_in_any_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Nothing is sent, because the platform is not a server: a delivery only waits.
    webhook = {
        "webhook_url": SecretStr("https://hooks.test/"),
        "webhook_secret": SecretStr("whsec_" + base64.b64encode(b"k" * 32).decode()),
    }
    platform = Platform(_settings(tmp_path).model_copy(update=webhook))
    mine, theirs = Scope.local(), Scope(org_id="local", user_id="someone-else")
    for scope in (mine, theirs):
        platform.save_workflow(scope, WorkflowDefinition.model_validate(_custom()))
        platform.sessions.open(scope)
        invited = platform.members.invite(
            scope, name="Ada", email=f"{scope.user_id}@example.com", role=Role.OWNER
        )
        scope = invited.member.scope  # everything from here on has her name
        brief = BriefDraft.model_validate(BRIEF)
        campaign = platform.campaigns.create(scope, name="Summer", workflow="ad-pack", brief=brief)
        platform.campaigns.generate(scope, campaign.id, revision=1)
        assert platform.runs.wait(30)
        price = FactDraft(label="Price", kind=FactKind.PRICE, value="29 EUR")
        platform.facts.add(scope, campaign.id, price)
        platform.sources.add(scope, campaign.id, SourceDraft(title="Survey", text="Cold water."))
        text = platform.campaigns.view(scope, campaign.id).content[0]
        platform.launch.approve(scope, campaign.id, text.item.id, version=text.newest)
        platform.facts.accept(scope, campaign.id, text.item.id, "29 EUR")
        platform.audiences.create(scope, AudienceText(name="Commuters", description="By train"))
        BrandCheckStore(platform._database).add(
            scope, campaign.id, f"run-{scope.user_id}", after=None
        )
        part = platform.refine.about(scope, campaign.id, text.item.id).parts[0]
        platform.refine.offer(scope, campaign.id, text.item.id, base=text.newest, part=part)
        platform.assistant.ask(scope, campaign.id, "Change the tone to calm")
        assert platform.runs.wait(30) and platform.assistant.runs.wait(30)
        platform.webhooks.send(scope, campaign.id, text.item.id, text.newest)
        report = b"Day,Channel,Clicks\n2026-12-31,Facebook,3"
        platform.results.add(scope, campaign.id, report, name="week.csv")
        visits = SiteRow(
            day=date(2026, 1, 5), channel="Facebook", tag="ads-1-v1", visits=5, key_events=1
        )
        PerformanceStore(platform._database).add_visits(
            scope,
            campaign.id,
            source="ga4",
            name="Google Analytics",
            rows=[visits],
            days=(visits.day, visits.day),
        )
        platform.results.set_target(scope, campaign.id, "clicks", 100)
        LearningStore(platform._database).answer(scope, "ecosip", ["groundbreaking"])
    platform.close()
    assert _rows(tmp_path, mine) == _rows(tmp_path, theirs)
    everything = {*CAMPAIGN_TABLES, *TENANT_TABLES}
    assert everything <= set(_rows(tmp_path, mine)), "fill the new table"

    monkeypatch.setenv("CF_MEMORY_DB", str(tmp_path / "memory.db"))
    monkeypatch.setenv("CF_PROVIDER", "fake")
    assert cli_main(["memory", "forget"]) == 1
    assert "1 custom workflows" in " ".join(capsys.readouterr().out.split())
    before = _rows(tmp_path, theirs)
    assert cli_main(["memory", "forget", "--yes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["workflows"] == 1
    # A table that is added later has to be emptied too.
    assert _rows(tmp_path, mine) == {} and _rows(tmp_path, theirs) == before


def _rows(tmp_path: Path, scope: Scope) -> dict[str, int]:
    """How many rows of ``scope`` every table with an owner has, if any."""
    counts = {}
    with closing(sqlite3.connect(tmp_path / "memory.db")) as conn:
        tables = [name for (name,) in conn.execute("SELECT name FROM sqlite_master")]
        for table in tables:
            columns = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
            if {"org_id", "user_id"} <= columns:
                where = "WHERE org_id = ? AND user_id = ?"
                ((n,),) = conn.execute(f'SELECT COUNT(*) FROM "{table}" {where}', _owner(scope))
                counts[table] = n
    return {table: n for table, n in counts.items() if n}


def _owner(scope: Scope) -> tuple[str, str]:
    return scope.org_id, scope.user_id
