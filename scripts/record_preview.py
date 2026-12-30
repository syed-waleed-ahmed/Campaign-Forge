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
from campaign_forge.exceptions import ConfigurationError  # noqa: E402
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

#: Made up for the preview, and its title says so.
SOURCE = {
    "title": "Sample interview with a customer",
    "text": (
        "I go by train, 50 minutes each way. I used to buy a plastic bottle at the station every "
        "morning, and half of it was warm before lunch. Now I fill mine at the tap in the office. "
        "It has to stand up to a day in a full backpack."
    ),
    "dated": "2026-10-20",
}

#: Not in the preview: they are about a server and who is signed in, what a model makes of a
#: website or a brief, or what Buffer and Brevo answer. The preview is connected to neither of
#: them.
LEFT_OUT = {
    "/session",
    "/sessions",
    "/sign-in",
    "/members",
    "/settings",
    "/brands/drafts/{draft_id}",
    "/campaign-types/suggestions/{suggestion_id}",
    "/campaigns/{campaign_id}/content/{content_id}/parts/{part}/buffer",
    "/campaigns/{campaign_id}/content/{content_id}/parts/{part}/brevo",
}

AUDIENCE = {
    "name": "On the way to work",
    "description": "People who buy a coffee or a bottle of water on the way to work.",
    "criteria": ["Travel to work at least three days a week", "Order things online"],
    "personas": [
        {
            "name": "The regular at the station",
            "description": "Buys a coffee before the train, always at the same counter.",
        }
    ],
}
BRAND = {
    "name": "EcoSip",
    "voice": "Plain and friendly, a little dry. It says what a thing does and stops there.",
    "tone_words": ["plain", "friendly", "dry"],
    "audience": "Grown-ups who have enough things already.",
    "values": ["Things that last", "No false promises"],
    "guidelines": [
        "Say what the bottle does before you say what it costs.",
        "Use short sentences.",
    ],
    "avoid": ["Promise what nobody has measured.", "Make fun of people who buy their coffee."],
    "preferred_terms": ["way to work", "four pieces"],
    "banned_terms": ["perfect", "revolutionary", "game changer"],
    "visual_style": "Morning light and plain tables. Nobody poses.",
    "disclaimers": [{"text": "Questions? Just answer this email.", "required_in": ["email"]}],
}

BRIEF = {
    "product_name": "EcoSip bottle",
    "product_description": "A steel bottle for water, coffee and tea. It has a double wall, "
    "holds 500 ml and keeps drinks cold for 24 hours or hot for 12. It comes apart into four "
    "pieces, the lid too, and all of them go in the dishwasher.",
    "goal": "500 orders from the online shop in the first six weeks",
    "tone": "Plain and friendly, a little dry",
    "channels": ["email", "instagram"],
    "objective": "sales",
    "budget": {"amount": 6000, "currency": "EUR"},
    "duration_weeks": 6,
    "key_messages": ["Water stays cold for 24 hours", "All of it goes in the dishwasher"],
    "exclusions": ["eco-friendly"],
    "language": "en",
}
FACTS = [
    ("Price", "price", "29 EUR", "Price list of October"),
    ("Stays cold", "number", "24 hours", "Test by the maker"),
    ("Stays hot", "number", "12 hours", "Test by the maker"),
    ("Size", "number", "500 ml", "Data sheet"),
    ("Cleaning", "claim", "All four pieces go in the dishwasher.", "Data sheet"),
]


#: So early that a visitor never comes before the last thing that happens in the sample.
FIRST_DAY = datetime(2026, 10, 26, tzinfo=timezone.utc)


#: The database counts them up, so that no two changes have the same time. How far depends on the
#: threads of a run, and no page shows them.
MICROSECONDS = re.compile(rb"(?<=:\d\d)\.\d{6}(?=Z|\+00:00)")


class Clock(datetime):
    """The time stands still until the script moves it."""

    time = FIRST_DAY

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
        return cls.time


def at(day: int, hour: int, minute: int) -> None:
    """Move the clock to this time of the ``day``-th day, a Monday being the first."""
    Clock.time = FIRST_DAY + timedelta(days=day - 1, hours=hour, minutes=minute)


def fixed_ids() -> Callable[[], uuid.UUID]:
    """A new sequence of ids for each function that asks for them.

    The threads of a run take turns differently each time, so with one sequence for all an id
    would depend on how many the others had taken.
    """
    sequences: dict[str, random.Random] = {}

    def next_id() -> uuid.UUID:
        caller = sys._getframe(1).f_code.co_qualname
        numbers = sequences.setdefault(caller, random.Random(caller))
        return uuid.UUID(int=numbers.getrandbits(128), version=4)

    return next_id


def fix_clock_and_ids() -> None:
    uuid.uuid4 = fixed_ids()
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
        if any(message.role == "assistant" for message in request.messages):
            # A second try would take the text of the next run without a word.
            why = request.messages[-1].content
            raise ConfigurationError(f"The sample text of {agent} was refused. {why}")
        answer = next(answers[agent])
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return text.replace("EVIDENCE", next(iter(evidence_ids_of(request)), ""))

    return respond


class Recorder:
    def __init__(self, platform: Platform) -> None:
        self._platform = platform
        self._client = TestClient(create_app(platform.settings, platform=platform))
        self._client.headers["X-API-Key"] = KEY

    def ask(self, method: str, path: str, file: bytes | None = None, **body: Any) -> Any:
        answer = self._client.request(method, API + path, content=file, json=body or None)
        if not answer.is_success:
            raise SystemExit(f"{method} {path}: {answer.status_code} {answer.text}")
        return answer.json()

    def campaign(self) -> str:
        """What happens to the sample campaign, from its brief to its first results."""
        at(1, 8, 30)
        brand = self.ask("POST", "/brands", **BRAND)
        audience = self.ask("POST", "/audiences", profile=AUDIENCE)
        brief = {**BRIEF, "target_audience": audience["brief_text"]}
        at(1, 9, 0)
        created = self.ask(
            "POST",
            "/campaigns",
            name="Bottle launch",
            workflow="full-campaign",
            brief=brief,
            brand_id=brand["id"],
            audience={"id": audience["id"], "revision": audience["revision"]},
        )
        base = f"/campaigns/{created['id']}"
        at(1, 9, 20)
        for label, kind, value, source in FACTS:
            self.ask("POST", f"{base}/facts", label=label, kind=kind, value=value, source=source)
        at(1, 9, 30)
        self.ask("POST", f"{base}/sources", **SOURCE)
        at(1, 9, 40)
        self._change(base, dates={"start": "2026-12-07", "end": "2027-01-17"})
        self._generate(base)

        at(2, 14, 10)
        text = self._text(base, "email")
        text["data"]["emails"][0]["subject"] = "Cold till tomorrow, hot till tonight"
        self._save(base, text, "The subject only spoke about water")

        at(3, 8, 50)
        self._change(base, brief={**brief, "channels": [*BRIEF["channels"], "google search"]})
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
            source="Price list of November",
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
        for name in ("copy", "ads", "email", "social"):
            text = self._text(base, name)
            self.ask(
                "POST", f"{base}/content/{text['id']}/approval", version=text["newest_version"]
            )

        at(8, 10, 0)
        self.ask("PUT", f"{base}/landing-page", url="https://example.com/ecosip")
        self.ask("PUT", f"{base}/results/targets/conversions", value=500)
        self.ask("PUT", f"{base}/results/targets/cpa", value=12)

        at(43, 7, 30)
        check = self.ask("GET", f"{base}/launch")
        self.ask(
            "POST",
            f"{base}/status",
            status="active",
            revision=check["revision"],
            check=check["digest"],
        )

        at(57, 9, 15)
        data = PREVIEW / "sample-data.csv"
        self.ask("POST", f"{base}/results/imports?name={data.name}", file=data.read_bytes())

        # Something to do for whoever opens the preview: a text with a gap and a word that the
        # brand does not use, not approved.
        at(58, 16, 20)
        text = self._text(base, "ads")
        text["data"]["variants"][3]["description"] = (
            "The perfect bottle for the way to work. We deliver to [countries]. 32 EUR."
        )
        self._save(base, text, "People ask where we deliver")
        return base

    def _change(self, base: str, **change: Any) -> None:
        self.ask("PATCH", base, revision=self.ask("GET", base)["revision"], **change)

    def _generate(self, base: str) -> None:
        self.ask("POST", f"{base}/generate", revision=self.ask("GET", base)["revision"])
        if not self._platform.runs.wait(60):
            raise SystemExit("The run did not end.")
        run = self.ask("GET", base)["run"]
        # A run can be completed without a step that it can do without.
        errors = [step["error"] for step in run["steps"] if step["error"]]
        if errors or run["status"] != "completed":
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
    def answers(self) -> tuple[dict[str, Any], dict[str, tuple[str, bytes]]]:
        """Every answer by its path and query, and every download with its file name."""
        schema = self._client.get("/openapi.json").json()
        answers: dict[str, Any] = {}
        files: dict[str, tuple[str, bytes]] = {}
        for template, operation in readable(schema).items():
            fixed = {
                parameter["name"]: choices(schema, parameter["schema"])
                for parameter in operation.get("parameters", [])
                if parameter["in"] == "path"
            }
            for path in list(self._addresses(template, fixed, answers)):
                for query in queries(schema, operation, answers, path):
                    key = path + (f"?{urlencode(sorted(query.items()))}" if query else "")
                    answer = self._client.get(API + key)
                    if not answer.is_success:  # an id of something else, or a text it does not have
                        continue
                    name = re.search(
                        r'filename="?([^";]+)', answer.headers.get("content-disposition", "")
                    )
                    is_json = answer.headers["content-type"].startswith("application/json")
                    content = MICROSECONDS.sub(b"", answer.content) if is_json else answer.content
                    if name:
                        files[key] = (name[1], content)
                    else:
                        answers[key] = json.loads(content)
        return answers, files

    def _addresses(
        self, template: str, fixed: dict[str, list[str]], answers: dict[str, Any]
    ) -> Iterator[str]:
        """The template with all its ``fixed`` values, and every id that an answer for a part of
        this address names.
        """
        before, parameter, after = (
            re.split(r"\{(\w+)\}", template, maxsplit=1) if "{" in template else (template, "", "")
        )
        if not parameter:
            yield template
            return
        found: dict[str, None] = dict.fromkeys(fixed.get(parameter, []))
        prefix = before.rstrip("/")
        while prefix and not found:
            if prefix in answers:
                found.update(dict.fromkeys(ids_in(answers[prefix])))
                break
            prefix = prefix.rpartition("/")[0]
        for value in found:
            yield from self._addresses(f"{before}{value}{after}", fixed, answers)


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
    if path.endswith("/results/compare"):
        tags = [text["tag"] for text in answers[path.removesuffix("/compare")]["texts"]]
        usual = {"rate": "click", "lift": "0.2"}
        return [{"first": a, "second": b, **usual} for a in tags for b in tags if a != b]
    asked = {
        parameter["name"]: parameter
        for parameter in operation.get("parameters", [])
        if parameter["in"] == "query"
    }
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
    required = any(parameter.get("required") for parameter in asked.values())
    return fixed if required else [{}, *fixed]


def choices(schema: dict[str, Any], kind: dict[str, Any]) -> list[str]:
    """The values of a parameter that has only a few."""
    if "$ref" in kind:
        kind = schema["components"]["schemas"][kind["$ref"].rpartition("/")[2]]
    options = [value for part in kind.get("anyOf", []) for value in choices(schema, part)]
    return [str(value) for value in kind.get("enum", [])] + options


def record(folder: Path) -> tuple[dict[str, Any], dict[str, tuple[str, bytes]]]:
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
    for name, data in files.values():
        (downloads / name).write_bytes(data)
    sample = {"answers": answers, "files": {key: name for key, (name, _) in files.items()}}
    text = json.dumps(sample, indent=1, ensure_ascii=True) + "\n"
    (PREVIEW / "sample.json").write_text(text, encoding="utf-8", newline="\n")
    print(f"Recorded {len(answers)} answers and {len(files)} downloads, {len(text) // 1024} KB.")


if __name__ == "__main__":
    main()
