"""Who may do what: every endpoint of the API, for every role and from another workspace.

An endpoint that is added later is in these tests by itself. It needs a line in
``api/permissions.py``, and in ``_fill`` a value for each new name in its address.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from campaign_forge.api import create_app
from campaign_forge.api.gate import scope_for
from campaign_forge.api.permissions import ENDPOINTS, OPEN
from campaign_forge.api.v1 import create_v1_router
from campaign_forge.api.v2 import create_router
from campaign_forge.domain import Member, Permission, Role, Scope
from campaign_forge.domain.audience import AudienceText
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.domain.campaign_sources import SourceDraft
from campaign_forge.domain.facts import FactDraft, FactKind
from campaign_forge.orchestration.definition import WorkflowDefinition
from campaign_forge.security.limits import SlidingWindowLimiter
from campaign_forge.services import LoginLinks, Platform
from campaign_forge.services.results_sources import Asked
from campaign_forge.tools.google_analytics import GoogleAnalytics
from tests import campaign_data
from tests.fake_google import PROPERTY, FakeGoogle, account
from tests.fake_services import FakeServices, fake_services
from tests.member_helpers import WEB, as_member, join, quick
from tests.test_api import _custom
from tests.test_api_v2 import ALPHA, BETA, BRIEF, _settings

HERE = Scope.local()
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
#: Everybody who can ask for something, with what they may do.
ACTORS: dict[str, frozenset[Permission]] = {
    **{role.value: role.permissions for role in Role},
    "local": frozenset(Permission),
    "key": frozenset(Permission) - {Permission.MEMBERS},
}
#: A name that is in every text field of the workspace that nobody else may see.
SECRET = "Zanzibar"


@pytest.fixture
def services() -> Iterator[FakeServices]:
    """Buffer and Brevo."""
    with fake_services() as fake:
        yield fake


@pytest.fixture
def platform(tmp_path: Path, services: FakeServices) -> Iterator[Platform]:
    google = FakeGoogle([("2026-01-05", SECRET.lower(), "ads-1-v1", 5, 1)])
    built = quick(
        Platform(
            _settings(
                tmp_path,
                api_rate_limit=10_000,
                api_run_limit=1000,
                webhook_url="https://hooks.test/",  # nothing is sent: no server runs here
                webhook_secret="whsec_" + base64.b64encode(b"k" * 32).decode(),
            ),
            clients=services.clients(),
            google_analytics=GoogleAnalytics(PROPERTY, account, transport=google.transport),
        )
    )
    yield built
    built.runs.wait(30)
    built.close()


@pytest.fixture
def app(platform: Platform) -> FastAPI:
    return create_app(platform.settings, platform=platform, links=LoginLinks())


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _paths(app: FastAPI) -> dict[str, dict[str, Any]]:
    """Every endpoint that asks for a permission, with its part of the schema."""
    return {
        f"{method.upper()} {path}": operation
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/api/")
        for method, operation in operations.items()
    }


# --------------------------------------------------------------------------- #
# The table
# --------------------------------------------------------------------------- #
def test_every_endpoint_has_a_permission(app: FastAPI, platform: Platform) -> None:
    limiter = SlidingWindowLimiter(1)
    routers = (
        create_v1_router(platform, platform.settings, limiter),
        create_router(platform, limiter),
    )
    routes = {
        f"{method} {getattr(route, 'path', '')}"
        for router in routers
        for route in router.routes
        for method in getattr(route, "methods", None) or ()
    }
    found = routes | set(_paths(app))
    assert found - set(ENDPOINTS) == set(), "write what they need into api/permissions.py"
    assert set(ENDPOINTS) - found == set(), "these are gone: remove them from api/permissions.py"


def test_whoever_is_not_signed_in_can_only_sign_in() -> None:
    is_open = {endpoint for endpoint, needed in ENDPOINTS.items() if needed is OPEN}
    assert is_open == {
        "GET /api/v2/sign-in",
        "POST /api/v2/sign-in",
        "POST /api/v2/sign-in/link",
        "POST /api/v2/sign-in/link/password",
    }


@pytest.mark.parametrize("path", ["/api/v2/new", "/api/v3/new", "/api/v2/campaigns/{x}/new"])
def test_an_endpoint_that_nobody_declared_is_refused(
    app: FastAPI, client: TestClient, platform: Platform, path: str
) -> None:
    called = []

    @app.get(path)
    def new() -> None:
        called.append(1)

    _, owner = join(platform, "Ada")
    address = path.replace("{x}", "1")
    for headers in (as_member(owner), {"X-API-Key": ALPHA}):
        answer = client.get(address, headers=headers)
        assert answer.status_code in (401, 403), answer.text
        if path.startswith("/api/v2/"):
            assert "api/permissions.py" in answer.json()["error"]["message"]
    assert not called


def test_each_role_can_do_what_the_one_before_it_can() -> None:
    before: frozenset[Permission] = frozenset()
    for role in Role:
        assert before < role.permissions
        before = role.permissions
    assert before == set(Permission)


# --------------------------------------------------------------------------- #
# Every endpoint, every role
# --------------------------------------------------------------------------- #
def _tokens(platform: Platform) -> dict[str, Callable[[], dict[str, str]]]:
    """For each actor what gives it the headers of a new session: some endpoints end one."""

    def headers(member: Member) -> dict[str, str]:
        found = platform.members._store.with_password(member.email)
        assert found is not None
        opened = platform.sessions.open_for(member, found[1])
        assert opened is not None
        return as_member(opened[0])

    tokens: dict[str, Callable[[], dict[str, str]]] = {}
    for role in reversed(Role):  # the first one is an owner
        member, _ = join(platform, role.value.title(), role)
        tokens[role.value] = lambda member=member: headers(member)  # type: ignore[misc]
    join(platform, "Second")  # so that none of them is the last owner
    tokens["local"] = lambda: as_member(platform.sessions.open(HERE)[0])
    tokens["key"] = lambda: {"X-API-Key": ALPHA}
    return tokens


def test_every_role_at_every_endpoint(app: FastAPI, client: TestClient, platform: Platform) -> None:
    """403 ``forbidden`` for exactly those who may not. The others get any other answer: here
    it is often 404 or 422, because nothing is there and no body is sent."""
    tokens = _tokens(platform)
    assert set(tokens) == set(ACTORS)
    wrong = []
    for endpoint in _paths(app):
        method, path = endpoint.split(" ")
        needed = ENDPOINTS[endpoint]
        url = re.sub(r"\{\w+\}", "1", path)
        nobody = client.request(method, url, headers=WEB)
        if (nobody.status_code == 401) is (needed is OPEN):
            wrong.append((endpoint, "not signed in", nobody.status_code))
        for actor, granted in ACTORS.items():
            if path.startswith("/api/v1/") and actor != "key":
                continue  # a session is not for API v1
            answer = client.request(method, url, headers=tokens[actor]())
            client.cookies.clear()
            refused = answer.status_code == 403 and answer.json()["error"]["type"] == "forbidden"
            if refused is (needed is OPEN or needed in granted) or answer.status_code == 401:
                wrong.append((endpoint, actor, answer.status_code))
    assert wrong == []


def test_a_session_is_not_for_api_v1(client: TestClient, platform: Platform) -> None:
    _, token = join(platform, "Ada")
    assert client.get("/api/v1/agents", headers=as_member(token)).status_code == 401


# --------------------------------------------------------------------------- #
# Another workspace
# --------------------------------------------------------------------------- #
def _fill(platform: Platform, scope: Scope) -> dict[str, str]:
    """Something of every kind in a workspace, and what stands in the addresses for it."""
    brand = platform.brands.create(scope, _brand())
    audience = platform.audiences.create(
        scope, AudienceText(name=f"{SECRET} riders", description=SECRET)
    )
    platform.save_workflow(scope, WorkflowDefinition.model_validate(_custom()))
    brief = BriefDraft.model_validate({**BRIEF, "product_name": SECRET})
    campaign = platform.campaigns.create(scope, name=SECRET, workflow="ad-pack", brief=brief)
    platform.sources.add(scope, campaign.id, SourceDraft(title=SECRET, text=f"{SECRET} leaks."))
    (given,) = platform.sources.view(scope, campaign.id).lines
    platform.campaigns.generate(scope, campaign.id, revision=2)
    assert platform.runs.wait(30)
    text = platform.campaigns.view(scope, campaign.id).content[0]
    price = FactDraft(label=SECRET, kind=FactKind.PRICE, value="29 EUR")
    fact = platform.facts.add(scope, campaign.id, price)
    platform.launch.approve(scope, campaign.id, text.item.id, version=1)
    delivery = platform.webhooks.send(scope, campaign.id, text.item.id, 1)
    accepted = platform.facts.accept(scope, campaign.id, text.item.id, "29 EUR")
    report = b"Day,Channel,Clicks\n2026-12-31,Facebook,3"
    imported = platform.results.add(scope, campaign.id, report, name=f"{SECRET}.csv")
    january = Asked(date(2026, 1, 1), date(2026, 1, 31))
    seen = platform.result_sources.look(scope, campaign.id, "ga4", january)
    platform.result_sources.save(scope, campaign.id, "ga4", january, seen.fingerprint)
    platform.results.set_target(scope, campaign.id, "clicks", 100)
    part = platform.refine.about(scope, campaign.id, text.item.id).parts[0]
    platform.refine.offer(scope, campaign.id, text.item.id, base=1, part=part)
    platform.assistant.ask(scope, campaign.id, "Change the tone to calm")
    assert platform.runs.wait(30) and platform.assistant.runs.wait(30)
    (options,) = platform.refine.about(scope, campaign.id, text.item.id).offers
    ((proposal,),) = (
        turn.proposals for turn in platform.assistant.conversation(scope, campaign.id).turns
    )
    draft = platform.brand_drafts.start(scope, f"{SECRET.lower()}.test")
    suggestion = platform.type_advice.start(scope, brief)
    assert platform.runs.wait(30)
    # Buffer takes posts and Brevo takes emails. The campaign with the ads has none of both.
    letters = campaign_data.campaign(platform, scope=scope, name=f"{SECRET} letters")
    social, email = (
        campaign_data.item_id(platform, letters, name, scope) for name in ("social", "email")
    )
    for item in (social, email):
        platform.launch.approve(scope, letters, item, version=1)
    platform.connectors.send_post(scope, letters, social, 1, 1, channel_id="li")
    platform.connectors.send_email(scope, letters, email, 1, 1, sender_id=7)
    (run,) = (r for r in platform.executions(scope).runs if r.workflow_id == "ad-pack")
    return {
        "campaign_id": campaign.id,
        "content_id": text.item.id,
        "fact_id": fact.id,
        "source_id": given.source.id,
        "accepted_id": accepted.review.accepted[0].id,
        "import_id": imported.id,
        "metric": "clicks",
        "options_id": options.options.id,
        "proposal_id": proposal.proposal.id,
        "delivery_id": delivery.id,
        "brand_id": brand.brand.id,
        "draft_id": draft.id,
        "suggestion_id": suggestion.id,
        "audience_id": audience.audience.id,
        "run_id": run.run_id,
        "execution_id": run.run_id,
        "step_id": "copy",
        "member_id": platform.members.all(scope)[0].id,
        "workflow_id": "lean-ads",
        "number": "1",
        "file": "ads.csv",
        "source": "ga4",
        "part": "1",
        "buffer": f"{letters}/content/{social}",
        "brevo": f"{letters}/content/{email}",
    }


def _brand() -> Any:
    from campaign_forge.domain.brand import BrandProfile

    return BrandProfile(name=f"{SECRET} brand", voice="Plain and warm.")


def _example(schema: dict[str, Any], parts: dict[str, Any], ids: dict[str, str], name: str) -> Any:
    """The smallest value that fits a schema. A field with the name of an id gets the id."""
    if "$ref" in schema:
        return _example(parts[schema["$ref"].rsplit("/", 1)[1]], parts, ids, name)
    if name in ids:
        return ids[name]
    for key in ("const", "default"):
        if schema.get(key) is not None:
            return schema[key]
    if "enum" in schema:
        return schema["enum"][0]
    for options in (schema.get("anyOf"), schema.get("oneOf"), schema.get("allOf")):
        if options:
            return _example(options[0], parts, ids, name)
    kind = schema.get("type")
    if kind == "object":
        fields = schema.get("properties", {})
        wanted = {*schema.get("required", ()), *(set(fields) & set(ids))}
        return {field: _example(fields[field], parts, ids, field) for field in sorted(wanted)}
    if kind == "array":
        count = schema.get("minItems", 0)
        return [_example(schema["items"], parts, ids, "") for _ in range(count)]
    if kind in ("integer", "number"):
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return True
    return TEXTS.get(name) or "a" * max(1, schema.get("minLength", 1))


#: What the schema does not say about a field, and about a whole body.
TEXTS = {
    "url": "https://example.com",
    "email": "new@example.com",
    "value": "29 EUR",
    "quote": "29 EUR",
    "first": "ads-1-v1",
    "second": "ads-2-v1",
}
JANUARY = {"first_day": "2026-01-01", "last_day": "2026-01-31"}
BODIES = {
    "PUT /api/v2/campaigns/{campaign_id}/results/targets/{metric}": {"value": 100},
    "POST /api/v2/campaigns/{campaign_id}/results/sources/{source}/preview": JANUARY,
    "POST /api/v2/campaigns/{campaign_id}/results/sources/{source}/imports": {
        **JANUARY,
        "fingerprint": "f" * 64,
    },
}


def _request(
    app: FastAPI, endpoint: str, ids: dict[str, str]
) -> tuple[str, str, dict[str, Any] | None, dict[str, Any]]:
    """A complete request for an endpoint: method, address, body and query."""
    method, path = endpoint.split(" ")
    schema = app.openapi()
    operation = schema["paths"][path][method.lower()]
    parts = schema.get("components", {}).get("schemas", {})
    # In an address a part is a number, and in a body a field such as "headline".
    given_ids = {name: value for name, value in ids.items() if name != "part"}
    query = {
        given["name"]: _example(given["schema"], parts, given_ids, given["name"])
        for given in operation.get("parameters", ())
        if given["in"] == "query" and (given.get("required") or given["name"] in given_ids)
    }
    content = operation.get("requestBody", {}).get("content", {})
    body = None
    if "application/json" in content:
        body = BODIES.get(endpoint) or _example(
            content["application/json"]["schema"], parts, given_ids, ""
        )
    service = path.rsplit("/", 1)[1]
    if service in ("buffer", "brevo"):  # a text of a kind that it takes
        campaign, _, content = ids[service].split("/")
        ids = {**ids, "campaign_id": campaign, "content_id": content}
    return method, path.format_map(ids), body, query


#: The same for everybody.
SHARED = {"GET /api/v1/agents/{agent_id}"}


def test_no_id_opens_anything_of_another_workspace(
    app: FastAPI, client: TestClient, platform: Platform
) -> None:
    """Eve owns a workspace of her own, so nothing is refused for her role."""
    ada, _ = join(platform, "Ada")
    ids = _fill(platform, ada.scope)
    _, eve = join(platform, "Eve", scope=scope_for(BETA))
    before = _everything(platform, ada.scope, ids)
    wrong = []
    for endpoint in _paths(app):
        if "{" not in endpoint or endpoint in SHARED:
            continue
        assert set(re.findall(r"\{(\w+)\}", endpoint)) <= set(ids), f"add an id for {endpoint}"
        method, url, body, query = _request(app, endpoint, ids)
        headers = {"X-API-Key": BETA} if url.startswith("/api/v1/") else as_member(eve)
        answer = client.request(method, url, json=body, params=query, headers=headers)
        kind = answer.json()["error"]["type"] if answer.content else ""
        if (answer.status_code, kind) != (404, "not_found") or SECRET in answer.text:
            wrong.append((endpoint, answer.status_code, answer.text[:200]))
    assert not wrong, "\n".join(map(str, wrong))
    assert _everything(platform, ada.scope, ids) == before


def _everything(platform: Platform, scope: Scope, ids: dict[str, str]) -> tuple[Any, ...]:
    view = platform.campaigns.view(scope, ids["campaign_id"])
    entries, _ = platform.reviews.activity(scope, ids["campaign_id"], limit=100)
    return (view, entries, platform.members.all(scope), platform.brands.all(scope))


def test_the_same_requests_work_for_the_owner(
    app: FastAPI, client: TestClient, platform: Platform
) -> None:
    """The test before proves nothing if its ids are wrong. So each request that only reads
    finds something for the people of the workspace."""
    ada, token = join(platform, "Ada")
    ids = _fill(platform, ada.scope)
    for endpoint in _paths(app):
        method, url, body, query = _request(app, endpoint, {**ids, "agent_id": "ad_copy_writer"})
        if method != "GET" or "{" not in endpoint or url.startswith("/api/v1/"):
            continue
        if endpoint.endswith("/results/compare"):
            continue  # needs the numbers of two texts
        answer = client.request(method, url, json=body, params=query, headers=as_member(token))
        assert answer.status_code == 200, (endpoint, answer.text)


def test_no_list_shows_anything_of_another_workspace(
    app: FastAPI, client: TestClient, platform: Platform
) -> None:
    ada, token = join(platform, "Ada")
    ids = _fill(platform, ada.scope)
    _, eve = join(platform, "Eve", scope=scope_for(BETA))
    own = {value for name, value in ids.items() if name.endswith("_id") and "-" in value}
    seen = 0
    for endpoint in _paths(app):
        if not endpoint.startswith("GET /api/v2/") or "{" in endpoint:
            continue
        _, url, _, query = _request(app, endpoint, ids)
        for params in ({}, query):  # also with an id of the other workspace as a filter
            text = client.get(url, params=params, headers=as_member(eve)).text
            assert SECRET not in text and not [one for one in own if one in text], endpoint
        text = client.get(url, headers=as_member(token)).text
        seen += SECRET in text
    assert seen >= 3  # campaigns, brands and audiences have it in them


@pytest.mark.parametrize("field", ["brand_id", "audience"])
def test_no_body_takes_an_id_of_another_workspace(
    client: TestClient, platform: Platform, field: str
) -> None:
    ada, _ = join(platform, "Ada")
    ids = _fill(platform, ada.scope)
    _, eve = join(platform, "Eve", scope=scope_for(BETA))
    value: Any = ids["brand_id"]
    if field == "audience":
        value = {"id": ids["audience_id"], "revision": 1}
    body = {"name": "Mine", "workflow": "ad-pack", "brief": BRIEF}
    headers = as_member(eve)
    made_up = {"id": "aud-1", "revision": 1} if field == "audience" else "aud-1"

    def refused(method: str, url: str, body: dict[str, Any]) -> None:
        """Exactly as an id that does not exist: the answer does not say that this one does."""
        said = []
        for used in (value, made_up):
            answer = client.request(method, url, json={**body, field: used}, headers=headers)
            assert answer.status_code == 400, answer.text
            name = used if isinstance(used, str) else used["id"]
            said.append(answer.json()["error"]["message"].replace(name, ""))
        assert said[0] == said[1]

    refused("POST", "/api/v2/campaigns", body)
    mine = client.post("/api/v2/campaigns", json=body, headers=headers).json()
    refused("PATCH", f"/api/v2/campaigns/{mine['id']}", {"revision": 1})
