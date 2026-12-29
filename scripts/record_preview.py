"""Record the sample campaign of the public preview (ADR-068).

python scripts/record_preview.py

A real server goes through a small campaign with the offline demo in the place of a model. The
texts in web/preview/texts.json are its answers. Every answer of the API that the app can ask
for is then written to web/preview/sample.json, and the downloads to web/preview/public/sample.
The clock and the ids are fixed, so a new recording differs only where the program does.
"""

from __future__ import annotations

import itertools
import json
import random
import re
import shutil
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from campaign_forge.api import create_app  # noqa: E402
from campaign_forge.config import isolated_settings  # noqa: E402
from campaign_forge.evaluation.offline import OfflineSearch, offline_responder  # noqa: E402
from campaign_forge.evaluation.offline.request import evidence_ids_of  # noqa: E402
from campaign_forge.orchestration import WorkflowEngine, templates  # noqa: E402
from campaign_forge.orchestration.store import JsonFileRunStore  # noqa: E402
from campaign_forge.providers.base import CompletionRequest  # noqa: E402
from campaign_forge.providers.fake import FakeProvider  # noqa: E402
from campaign_forge.providers.router import ProviderRouter  # noqa: E402
from campaign_forge.services import Platform  # noqa: E402
from campaign_forge.tools import ToolBox  # noqa: E402

PREVIEW = ROOT / "web" / "preview"
API = "/api/v2"
KEY = "preview-recording-key"

#: Not in the preview: they are about a server and who is signed in.
LEFT_OUT = {"/session", "/sessions", "/settings"}

BRIEF = {
    "product_name": "EcoSip bottle",
    "product_description": "A steel bottle for water, coffee and tea. It has a double wall, "
    "holds 500 ml and keeps drinks cold for 24 hours or hot for 12. It comes apart into four "
    "pieces, the lid too, and all of them go in the dishwasher.",
    "target_audience": "People who buy a coffee or a bottle of water on the way to work",
    "goal": "500 orders from the online shop in the first six weeks",
    "tone": "Plain and friendly, a little dry",
    "channels": ["email", "instagram"],
}
FACTS = [
    ("Price", "price", "29 EUR", "Price list of November"),
    ("Stays cold", "number", "24 hours", "Test by the maker"),
    ("Stays hot", "number", "12 hours", "Test by the maker"),
    ("Size", "number", "500 ml", "Data sheet"),
    ("Cleaning", "claim", "All four pieces go in the dishwasher.", "Data sheet"),
]


FIRST_DAY = datetime(2026, 11, 30, tzinfo=timezone.utc)


class Clock(datetime):
    """The time stands still until the script moves it."""

    time = FIRST_DAY

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
        return cls.time


def at(day: int, hour: int, minute: int) -> None:
    """Move the clock to this time of the ``day``-th day, a Monday being the first."""
    Clock.time = FIRST_DAY + timedelta(days=day - 1, hours=hour, minutes=minute)


def fix_clock_and_ids() -> None:
    numbers = random.Random(68)
    uuid.uuid4 = lambda: uuid.UUID(int=numbers.getrandbits(128), version=4)
    for name, module in list(sys.modules.items()):
        if name.startswith("campaign_forge") and getattr(module, "datetime", None) is datetime:
            module.datetime = Clock  # type: ignore[attr-defined]


def sample_texts() -> Callable[[CompletionRequest], str]:
    """Answers with the texts of the sample, and with those of the offline demo for the rest."""
    texts = json.loads((PREVIEW / "texts.json").read_text(encoding="utf-8"))["answers"]
    answers = {
        agent: iter([*given, *itertools.repeat(given[-1], 9)]) for agent, given in texts.items()
    }

    def respond(request: CompletionRequest) -> str:
        agent = request.metadata.get("agent", "")
        if agent not in answers or request.metadata.get("phase") == "plan":
            return offline_responder(request)
        answer = next(answers[agent])
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return text.replace("EVIDENCE", next(iter(evidence_ids_of(request)), ""))

    return respond


class Recorder:
    def __init__(self, platform: Platform) -> None:
        self._platform = platform
        self._client = TestClient(create_app(platform.settings, platform=platform))
        self._client.headers["X-API-Key"] = KEY

    def ask(self, method: str, path: str, **body: Any) -> Any:
        answer = self._client.request(method, API + path, json=body or None)
        if not answer.is_success:
            raise SystemExit(f"{method} {path}: {answer.status_code} {answer.text}")
        return answer.json()

    def campaign(self) -> str:
        """What happens to the sample campaign, from its brief to the launch check."""
        at(1, 9, 0)
        created = self.ask(
            "POST", "/campaigns", name="Bottle launch", workflow="full-campaign", brief=BRIEF
        )
        base = f"/campaigns/{created['id']}"
        at(1, 9, 20)
        for label, kind, value, source in FACTS:
            self.ask("POST", f"{base}/facts", label=label, kind=kind, value=value, source=source)
        at(1, 9, 40)
        self._change(base, dates={"start": "2027-01-11", "end": "2027-02-21"})
        self._generate(base)

        at(2, 14, 10)
        text = self._text(base, "email")
        text["data"]["emails"][0]["subject"] = "Cold till tomorrow, hot till tonight"
        self._save(base, text, "The subject only spoke about water")

        at(3, 8, 50)
        self._change(base, brief={**BRIEF, "channels": [*BRIEF["channels"], "google search"]})
        at(3, 9, 5)
        self._generate(base)

        at(4, 11, 30)
        sheet = self.ask("GET", f"{base}/facts")
        price = next(fact for fact in sheet["facts"] if fact["label"] == "Price")
        sheet = self.ask(
            "PUT",
            f"{base}/facts/{price['id']}",
            revision=price["revision"],
            label="Price",
            kind="price",
            value="32 EUR",
            source="Price list of December",
        )
        price = next(fact for fact in sheet["facts"] if fact["label"] == "Price")
        for old in price["old_texts"]:
            self.ask(
                "POST",
                f"{base}/facts/{price['id']}/replace",
                revision=price["revision"],
                content_id=old["content_id"],
                base_version=old["version"],
            )
        at(4, 11, 45)
        for name in ("copy", "email", "social"):
            text = self._text(base, name)
            self.ask(
                "POST", f"{base}/content/{text['id']}/approval", version=text["newest_version"]
            )
        return base

    def _change(self, base: str, **change: Any) -> None:
        self.ask("PATCH", base, revision=self.ask("GET", base)["revision"], **change)

    def _generate(self, base: str) -> None:
        self.ask("POST", f"{base}/generate", revision=self.ask("GET", base)["revision"])
        if not self._platform.runs.wait(60):
            raise SystemExit("The run did not end.")
        run = self.ask("GET", base)["run"]
        if run["status"] != "completed":
            errors = [step["error"] for step in run["steps"] if step["error"]]
            raise SystemExit(f"The run is {run['status']}: {errors}")

    def _text(self, base: str, name: str) -> Any:
        items = self.ask("GET", base)["content"]
        item = next(item for item in items if item["name"] == name)
        return self.ask("GET", f"{base}/content/{item['id']}")

    def _save(self, base: str, text: Any, note: str) -> None:
        self.ask(
            "POST",
            f"{base}/content/{text['id']}/versions",
            base_version=text["newest_version"],
            data=text["data"],
            note=note,
        )

    # ------------------------------------------------------------------ #
    # What the API answers now
    # ------------------------------------------------------------------ #
    def answers(self) -> tuple[dict[str, Any], dict[str, tuple[str, str]]]:
        """Every answer by its path and query, and every download with its file name."""
        schema = self._client.get("/openapi.json").json()
        answers: dict[str, Any] = {}
        files: dict[str, tuple[str, str]] = {}
        for template, operation in readable(schema).items():
            for path in list(self._addresses(template, answers)):
                for query in queries(schema, operation, answers, path):
                    key = path + (f"?{urlencode(sorted(query.items()))}" if query else "")
                    answer = self._client.get(API + key)
                    if not answer.is_success:  # an id of something else, or a text it does not have
                        continue
                    name = re.search(
                        r'filename="?([^";]+)', answer.headers.get("content-disposition", "")
                    )
                    if name:
                        files[key] = (name[1], answer.text)
                    else:
                        answers[key] = answer.json()
        return answers, files

    def _addresses(self, template: str, answers: dict[str, Any]) -> Iterator[str]:
        """The template with every id in it that an answer for a part of this address names."""
        before, parameter, after = (
            re.split(r"\{(\w+)\}", template, maxsplit=1) if "{" in template else (template, "", "")
        )
        if not parameter:
            yield template
            return
        found: dict[str, None] = {}
        prefix = before.rstrip("/")
        while prefix:
            if prefix in answers:
                found.update(dict.fromkeys(ids_in(answers[prefix])))
                break
            prefix = prefix.rpartition("/")[0]
        for value in found:
            yield from self._addresses(f"{before}{value}{after}", answers)


def readable(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """What can be asked for, by its path below the API, the short paths first."""
    paths = {
        path.removeprefix(API): methods["get"]
        for path, methods in schema["paths"].items()
        if path.startswith(API) and "get" in methods
    }
    return {
        path: paths[path]
        for path in sorted(paths, key=lambda p: (p.count("/"), p))
        if path not in LEFT_OUT
    }


def ids_in(answer: Any) -> Iterator[str]:
    if isinstance(answer, dict):
        if isinstance(answer.get("id"), str):
            yield answer["id"]
        answer = list(answer.values())
    if isinstance(answer, list):
        for part in answer:
            yield from ids_in(part)


def queries(
    schema: dict[str, Any], operation: dict[str, Any], answers: dict[str, Any], path: str
) -> list[dict[str, str]]:
    """The queries of the app for a path. A filter with fixed values needs no line here."""
    if path.endswith("/plan"):
        texts = [item["name"] for item in answers[path.removesuffix("/plan")]["content"]]
        return [{}, {"fresh": "true"}, *({"only": name} for name in texts)]
    asked = {parameter["name"]: parameter for parameter in operation.get("parameters", [])}
    if "version" in asked or "old" in asked:
        item = path.removesuffix("/compare")
        campaign = item.partition("/content/")[0]
        newest = next(
            (c["version"] for c in answers[campaign]["content"] if item.endswith(c["id"])), 0
        )
        versions = [str(number) for number in range(1, newest + 1)]
        if "version" in asked:
            return [{"version": number} for number in versions]
        return [{"old": old, "new": new} for old in versions for new in versions if old != new]
    fixed = [
        {name: value}
        for name, parameter in asked.items()
        for value in choices(schema, parameter.get("schema", {}))
    ]
    required = any(p.get("required") and p.get("in") == "query" for p in asked.values())
    return fixed if required else [{}, *fixed]


def choices(schema: dict[str, Any], kind: dict[str, Any]) -> list[str]:
    """The values of a parameter that has only a few."""
    if "$ref" in kind:
        kind = schema["components"]["schemas"][kind["$ref"].rpartition("/")[2]]
    options = [value for part in kind.get("anyOf", []) for value in choices(schema, part)]
    return [str(value) for value in kind.get("enum", [])] + options


def record(folder: Path) -> tuple[dict[str, Any], dict[str, tuple[str, str]]]:
    """Run the sample campaign with its data in ``folder``, and ask for everything."""
    settings = isolated_settings(
        provider="fake",
        memory_db=folder / "memory.db",
        runs_dir=folder / "runs",
        api_keys=KEY,
        api_rate_limit=10_000,
        api_run_limit=1_000,
    )
    router = ProviderRouter(settings)
    router.add_provider("fake", FakeProvider(sample_texts()))
    engine = WorkflowEngine(
        templates.default_registry(),
        router,
        store=JsonFileRunStore(settings.runs_dir),
        tools=ToolBox([OfflineSearch()]),
    )
    platform = Platform(settings, engine=engine)
    try:
        recorder = Recorder(platform)
        recorder.campaign()
        return recorder.answers()
    finally:
        platform.close()


def main() -> None:
    fix_clock_and_ids()
    with tempfile.TemporaryDirectory() as folder:
        answers, files = record(Path(folder))
    downloads = PREVIEW / "public" / "sample"
    shutil.rmtree(downloads, ignore_errors=True)
    downloads.mkdir(parents=True)
    for name, text in files.values():
        (downloads / name).write_text(text, encoding="utf-8", newline="\n")
    sample = {"answers": answers, "files": {key: name for key, (name, _) in files.items()}}
    text = json.dumps(sample, indent=1, ensure_ascii=True) + "\n"
    (PREVIEW / "sample.json").write_text(text, encoding="utf-8", newline="\n")
    print(f"Recorded {len(answers)} answers and {len(files)} downloads, {len(text) // 1024} KB.")


if __name__ == "__main__":
    main()
