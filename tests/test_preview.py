"""The recording that the public preview shows fits the published API (ADR-068)."""

from __future__ import annotations

import importlib.util
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl
from uuid import UUID
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "web" / "preview"
AGAIN = "The preview needs a new recording: python scripts/record_preview.py"
#: Not in the preview, as in the script.
LEFT_OUT = {
    "/api/v2/session",
    "/api/v2/sessions",
    "/api/v2/sign-in",
    "/api/v2/members",
    "/api/v2/settings",
    "/api/v2/brands/drafts/{draft_id}",
    "/api/v2/campaign-types/suggestions/{suggestion_id}",
    "/api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/buffer",
    "/api/v2/campaigns/{campaign_id}/content/{content_id}/parts/{part}/brevo",
}

SAMPLE: dict[str, Any] = json.loads((PREVIEW / "sample.json").read_text(encoding="utf-8"))
SCHEMA: dict[str, Any] = json.loads((ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
ASKED: dict[str, dict[str, Any]] = {
    path: methods["get"]
    for path, methods in SCHEMA["paths"].items()
    if path.startswith("/api/v2") and "get" in methods
}


def template_of(address: str) -> str:
    """The path in the schema that this address belongs to."""
    path = "/api/v2" + address.partition("?")[0]
    for template in ASKED:
        if re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", template), path):
            return template
    raise AssertionError(f"The API has no {path}. {AGAIN}")


def misfits(value: Any, kind: dict[str, Any], place: str = "") -> Iterator[str]:
    """Where a recorded value is not what the schema says. Every field has to be there."""
    if "$ref" in kind:
        kind = SCHEMA["components"]["schemas"][kind["$ref"].rpartition("/")[2]]
    if "anyOf" in kind:
        if all(any(misfits(value, option)) for option in kind["anyOf"]):
            yield f"{place}: {value!r:.80}"
        return
    if "enum" in kind and value not in kind["enum"]:
        yield f"{place}: {value!r:.80}"
    types = {"array": list, "boolean": bool, "null": type(None), "object": dict, "string": str}
    numbers = {"integer": int, "number": (int, float)}
    expected: Any = {**types, **numbers}.get(kind.get("type", ""), object)
    if not isinstance(value, expected) or (kind.get("type") in numbers and isinstance(value, bool)):
        yield f"{place}: {value!r:.80}"
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from misfits(item, kind.get("items", {}), f"{place}[{index}]")
    elif isinstance(value, dict) and "properties" in kind:
        for name in set(value) ^ set(kind["properties"]):
            yield f"{place}.{name}: {'not in the API' if name in value else 'missing'}"
        for name in set(value) & set(kind["properties"]):
            yield from misfits(value[name], kind["properties"][name], f"{place}.{name}")


def test_every_recorded_answer_fits_the_schema() -> None:
    wrong = []
    for address, answer in SAMPLE["answers"].items():
        operation = ASKED[template_of(address)]
        known = {parameter["name"] for parameter in operation.get("parameters", [])}
        query = {name for name, _ in parse_qsl(address.partition("?")[2])}
        wrong += [f"{address}: no query {name}" for name in query - known]
        kind = operation["responses"]["200"]["content"]["application/json"]["schema"]
        wrong += [f"{address} {found}" for found in misfits(answer, kind)]
    assert wrong == [], AGAIN


@pytest.mark.parametrize(
    ("change", "found"),
    [
        ({"newer": 1}, [".newer: not in the API"]),
        ({"campaigns": None}, [".campaigns: None"]),
        ({"campaigns": [{"items": "6"}]}, [".campaigns[0].items: '6'"]),
        ({"campaigns": [{"status": "live"}]}, [".campaigns[0].status: 'live'"]),
        ({"next": 3}, [".next: 3"]),
    ],
)
def test_a_wrong_answer_is_found(change: dict[str, Any], found: list[str]) -> None:
    answer = json.loads(json.dumps(SAMPLE["answers"]["/campaigns"]))
    for row in change.get("campaigns") or []:
        change = {"campaigns": [{**answer["campaigns"][0], **row}]}
    kind = {"$ref": "#/components/schemas/CampaignList"}
    assert list(misfits({**answer, **change}, kind)) == found
    del answer["next"]
    assert list(misfits(answer, kind)) == [".next: missing"]


def test_everything_that_a_page_can_ask_for_is_recorded() -> None:
    recorded = {template_of(address) for part in SAMPLE.values() for address in part}
    assert set(ASKED) - LEFT_OUT - recorded == set(), AGAIN


def test_every_download_is_there_and_says_that_it_is_simulated() -> None:
    files = {path.name: path for path in (PREVIEW / "public" / "sample").iterdir()}
    assert set(files) == set(SAMPLE["files"].values()), AGAIN
    for path in files.values():
        parts = [path.read_bytes()]
        if path.suffix == ".zip":
            with ZipFile(path) as archive:
                parts = [archive.read(name) for name in archive.namelist() if ".txt" not in name]
        for part in parts:
            assert re.search(rb"simulated|the offline demo", part, re.IGNORECASE), path.name


def test_an_id_does_not_depend_on_who_else_takes_one() -> None:
    spec = importlib.util.spec_from_file_location(
        "record_preview", ROOT / "scripts" / "record_preview.py"
    )
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    def of_a_text(take: Callable[[], UUID]) -> UUID:
        return take()

    def of_a_step(take: Callable[[], UUID]) -> UUID:
        return take()

    alone, together = script.fixed_ids(), script.fixed_ids()
    first, second = of_a_text(alone), of_a_text(alone)
    assert first != second
    assert of_a_step(together) != first
    assert of_a_text(together) == first
    of_a_step(together)
    assert of_a_text(together) == second


def test_every_sample_text_is_marked_as_simulated() -> None:
    texts = [answer for address, answer in SAMPLE["answers"].items() if "?version=" in address]
    assert texts
    assert all(text["version"]["simulated"] for text in texts)
