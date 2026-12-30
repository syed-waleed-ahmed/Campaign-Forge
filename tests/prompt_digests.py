"""Every prompt as a model gets it, and the digests that show that one changed.

Each agent runs on the fixed samples in ``data/prompt_samples.json``, so a prompt includes the
fragments that it shares with others. ``data/prompts/`` has one file for each agent with its
``prompt_version`` and the digests. After you changed or added a prompt::

    python -m tests.prompt_digests                  # write the digests of what changed
    python -m tests.prompt_digests --show ad_copy   # print the prompts of one agent
    python -m tests.prompt_digests --unreleased     # a version was raised since the release

The command refuses a changed prompt whose version is still the same. A file with a merge
conflict is written again, so run the command after a merge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from campaign_forge.agents.assistant import CampaignAssistantAgent
from campaign_forge.agents.library import refine
from campaign_forge.agents.library.options import WRITERS
from campaign_forge.agents.parts import part_at, parts_of
from campaign_forge.agents.schemas import (
    ARTICLE_KIND,
    BRIEF_KIND,
    CORE_COPY_KIND,
    EMAIL_KIND,
    MODELS_BY_KIND,
)
from campaign_forge.config import Settings
from campaign_forge.core import RunContext
from campaign_forge.core.agent import AgentSpec, visible
from campaign_forge.core.context import _second_try
from campaign_forge.domain import Artifact, Basis, Claim, Evidence, ProducedBy
from campaign_forge.domain.refine import (
    CHANGE_INPUT,
    CHANGE_KIND,
    OPTION_REQUEST_INPUT,
    OPTION_REQUEST_KIND,
    OptionRequest,
    TextChange,
)
from campaign_forge.domain.review import (
    PREVIOUS_DRAFT_INPUT,
    REVIEW_FEEDBACK_INPUT,
    REVIEW_KIND,
    REVIEW_SUBJECT_INPUT,
)
from campaign_forge.domain.sources import SOURCES_INPUT
from campaign_forge.evaluation.checklists import CHECKLISTS
from campaign_forge.exceptions import AgentError
from campaign_forge.models import CampaignBrief
from campaign_forge.orchestration import default_registry
from campaign_forge.orchestration.planner import LLMPlanner
from campaign_forge.orchestration.templates import TemplateInfo, classic_campaign
from campaign_forge.providers import CompletionRequest, FakeProvider, ProviderRouter
from campaign_forge.providers.structured import repair_instruction
from campaign_forge.tools import ToolBox
from campaign_forge.tools.base import ToolSpec

DATA = Path(__file__).with_name("data")
FOLDER = DATA / "prompts"
SAMPLES: dict[str, Any] = json.loads((DATA / "prompt_samples.json").read_text(encoding="utf-8"))
#: Prompts without a ``prompt_version``: no agent of the registry sends them.
NO_VERSION = "none"
_REVISION_INPUTS = (REVIEW_FEEDBACK_INPUT, PREVIOUS_DRAFT_INPUT)
#: Fields that hold a whole text, and the length that the scenario "long" gives them. A
#: document of the user is only longer when it is no table.
_LONG = {"body": 3900, "body_copy": 3900, ".md": 9000}


@dataclass(frozen=True)
class Prompt:
    """All prompts of one agent: the text of each scenario."""

    version: str
    #: Where to raise the version.
    source: str
    texts: Mapping[str, str]

    def as_file(self) -> str:
        digests = {
            name: hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
            for name, text in self.texts.items()
        }
        return json.dumps({"version": self.version, "digests": digests}, indent=2) + "\n"


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
_EVIDENCE = Evidence.create(
    source="https://example.org/lamps",
    title="Desk lamps",
    excerpt="RivalCo sells a desk lamp for students.",
    retrieved_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
)
_CLAIM = Claim(
    statement="RivalCo makes lamps for students.",
    basis=Basis.EXTERNAL_SOURCE,
    evidence_ids=(_EVIDENCE.id,),
)


class _Search:
    """A search tool with one fixed result."""

    spec = ToolSpec(id="wikipedia", name="Sample", description="One fixed result.", network=False)

    def search(self, query: str, *, limit: int = 3) -> list[Evidence]:
        return [_EVIDENCE]


def sample(kind: str, *, long: bool = False) -> Artifact:
    if kind not in SAMPLES["artifacts"]:
        raise LookupError(f"tests/data/prompt_samples.json has no artifact of the kind {kind}")
    data = SAMPLES["artifacts"][kind]
    return Artifact(
        kind=kind,
        data=_lengthened(data) if long else data,
        produced_by=ProducedBy(agent_id="test"),
        claims=(_CLAIM,),
        evidence=(_EVIDENCE,),
    )


def _lengthened(data: Any) -> Any:
    if isinstance(data, list):
        return [_lengthened(item) for item in data]
    if not isinstance(data, dict):
        return data
    result = {key: _lengthened(value) for key, value in data.items()}
    for key, limit in _LONG.items():
        if key == ".md" and str(data.get("name", "")).endswith(key):
            key = "content"
        if key in result:
            result[key] = f"{data[key]} " * (limit // (len(data[key]) + 1))
    return result


def _answers(*, first_is_bad: bool) -> Callable[[CompletionRequest], str]:
    by_contract = {
        model.__name__: SAMPLES["artifacts"][kind]
        for kind, model in MODELS_BY_KIND.items()
        if kind in SAMPLES["artifacts"]
    } | SAMPLES["answers"]
    asked: set[str] = set()

    def answer(request: CompletionRequest) -> str:
        agent, text = request.metadata["agent"], request.messages[-1].content
        if request.contract is None:
            again = "previous" in text
            if first_is_bad and not again and agent not in asked:
                asked.add(agent)
                return "No."
            texts = SAMPLES["texts"]
            if agent in texts["json"]:
                return json.dumps(texts["json"][agent])
            return str(texts["report" if "## " in text else "other"])
        name = request.contract.__name__
        if name not in by_contract:
            raise LookupError(f"tests/data/prompt_samples.json has no answer for {name}")
        value = by_contract[name]
        if name == "ChecklistVerdict":  # one answer for each question
            count = len(re.findall(r"^\d+\. ", text.partition("\nQuestions:\n")[2], re.MULTILINE))
            value = {"answers": value["answers"][:count]}
        return json.dumps(value)

    return answer


def _router(fake: FakeProvider) -> ProviderRouter:
    settings = Settings(_env_file=None, provider="fake")  # type: ignore[call-arg]
    return ProviderRouter(settings, providers={"fake": fake})


def _text(fake: FakeProvider) -> str:
    """The requests as text. A repair repeats an answer, so it is no prompt of the agent."""
    asked = [r.messages for r in fake.requests if len(r.messages) == 2]
    return "\n\n".join(f"[{m.role}]\n{m.content}" for messages in asked for m in messages)


def _render(agent: Any, inputs: Mapping[str, Artifact], *, bad: bool, tools: bool) -> str:
    fake = FakeProvider(_answers(first_is_bad=bad))
    ctx = RunContext.create(_router(fake))
    ctx.tools = ToolBox([_Search()]) if tools else None
    try:
        # As in a run: of the brief, an agent gets only the fields that it declares.
        agent().run({**inputs, **visible(agent.spec, inputs)}, ctx)
    except AgentError:
        if fake.requests:
            raise
        # It refuses to work with these inputs, for example a safety review without a text.
    return _text(fake)


def _needed(inputs: dict[str, Artifact]) -> dict[str, Artifact]:
    """The same with a brief that has only the fields that every brief has."""
    return {name: _without_options(a) if name == "brief" else a for name, a in inputs.items()}


def _without_options(brief: Artifact) -> Artifact:
    fields = CampaignBrief.model_fields
    data = {name: value for name, value in brief.data.items() if fields[name].is_required()}
    return brief.model_copy(update={"data": data})


def _scenarios(spec: AgentSpec) -> dict[str, dict[str, Artifact]]:
    """The inputs of an agent: only what it needs, all, a revision, long texts, and all with
    the optional fields of the brief. The others have none, so they show what a brief without
    them gives."""
    # What a person asked for has a prompt of its own: see ``_changes`` and ``_requests``.
    asked = (CHANGE_INPUT, OPTION_REQUEST_INPUT)
    every = {item.name: item.kind for item in spec.inputs if item.name not in asked}
    first = {name: kind for name, kind in every.items() if name not in _REVISION_INPUTS}
    if any(item.name == OPTION_REQUEST_INPUT for item in spec.inputs):
        inputs = {name: sample(kind) for name, kind in first.items()}
        # Its task is the one of the agent that wrote the text.
        asks = {kind: {**_needed(inputs), OPTION_REQUEST_INPUT: _request(kind)} for kind in WRITERS}
        return {**asks, "options": {**inputs, OPTION_REQUEST_INPUT: _request(EMAIL_KIND)}}
    found = {
        "plain": _needed({item.name: sample(item.kind) for item in spec.inputs if item.required}),
        "full": _needed({name: sample(kind) for name, kind in first.items()}),
        "revision": _needed({name: sample(kind) for name, kind in every.items()}),
        "long": _needed({name: sample(kind, long=True) for name, kind in every.items()}),
        "options": {name: sample(kind) for name, kind in first.items()},
    }
    if spec.output_kind != REVIEW_KIND:
        return found
    # A critic reads any text, and its questions depend on the kind.
    long = {**found["long"], REVIEW_SUBJECT_INPUT: sample(ARTICLE_KIND, long=True)}
    kinds = [ARTICLE_KIND, *CHECKLISTS]
    return {
        **{k: {**found["full"], REVIEW_SUBJECT_INPUT: sample(k)} for k in kinds},
        "long": long,
        "options": {**found["options"], REVIEW_SUBJECT_INPUT: sample(CORE_COPY_KIND)},
    }


def _request(kind: str) -> Artifact:
    """A request for options for the first single text in the sample of this kind."""
    data = SAMPLES["artifacts"][kind]
    part = next(part for part in parts_of(kind, data) if isinstance(part_at(data, part), str))
    asked = OptionRequest(
        item_id="itm-1", version=1, part=part, instruction="More playful.", kind=kind, data=data
    )
    return Artifact.from_model(OPTION_REQUEST_KIND, asked, produced_by=ProducedBy(agent_id="test"))


def _of_agent(agent: Any) -> Prompt:
    spec: AgentSpec = agent.spec
    texts: dict[str, str] = {}
    scenarios = _scenarios(spec)
    for name, inputs in scenarios.items():
        texts[name] = _render(agent, inputs, bad=False, tools=name != "plain")
    if spec.allowed_tools and SOURCES_INPUT in scenarios["full"]:
        # What it finds itself comes with rules of its own when the user gave no source.
        found = {n: a for n, a in scenarios["full"].items() if n != SOURCES_INPUT}
        texts["search"] = _render(agent, found, bad=False, tools=True)
    if "full" in scenarios:
        texts["refused"] = _render(agent, scenarios["full"], bad=True, tools=True)
    different = {n: t for n, t in texts.items() if t and t not in _before(texts, n)}
    source = "src/" + str(agent.__module__).replace(".", "/") + ".py"
    return Prompt(version=spec.prompt_version, source=source, texts=different)


def _before(texts: Mapping[str, str], name: str) -> list[str]:
    names = list(texts)
    return [texts[earlier] for earlier in names[: names.index(name)]]


def _changes() -> Prompt:
    """What a writer is told when a person asked for a change: after its task, the same for
    every writer."""
    given = {PREVIOUS_DRAFT_INPUT: sample(EMAIL_KIND)}
    with_brief = {**given, "brief": sample(BRIEF_KIND)}
    texts = {}
    for name, part, others in (
        ("whole", "", given),
        ("item", "emails.1", given),
        ("field", "emails.1.subject", given),
        ("language", "emails.1.subject", with_brief),
    ):
        asked = sample(CHANGE_KIND).as_model(TextChange).model_copy(update={"part": part})
        change = Artifact.from_model(CHANGE_KIND, asked, produced_by=ProducedBy(agent_id="test"))
        request = refine.change_request({**others, CHANGE_INPUT: change}, EMAIL_KIND, ())
        assert request is not None
        shape = refine.part_shape(request.edit) if request.edit else ""
        texts[name] = f"{request.ending}\n{shape}"
    return Prompt(refine.PROMPT_VERSION, "src/campaign_forge/agents/library/refine.py", texts)


def _planner() -> Prompt:
    """The planner on a catalog of its own: a new template does not change what it is told."""
    template = TemplateInfo("sample", "Sample", "A sample template.", classic_campaign)
    brief = sample(BRIEF_KIND)
    texts = {}
    for name, given in {"full": _without_options(brief), "options": brief}.items():
        fake = FakeProvider(_answers(first_is_bad=False))
        LLMPlanner(_router(fake), {"sample": template}).plan(CampaignBrief(**given.data))
        texts[name] = _text(fake)
    return Prompt(NO_VERSION, "src/campaign_forge/orchestration/planner.py", texts)


def _second_questions() -> Prompt:
    """What every agent adds after a wrong answer, and after one that was cut off."""
    request = CompletionRequest.from_prompts("", "")
    cut = _second_try(request, 1000, "cut off at the length limit").messages[-1].content
    texts = {"wrong": repair_instruction(ValueError("the error")), "cut off": cut}
    return Prompt(NO_VERSION, "src/campaign_forge/providers/structured.py", texts)


#: Prompts that no agent of the registry sends. A new one gets a line here.
OTHERS: dict[str, Callable[[], Prompt]] = {
    "campaign_assistant": lambda: _of_agent(CampaignAssistantAgent),
    "changes": _changes,
    "planner": _planner,
    "second_questions": _second_questions,
}


@lru_cache(maxsize=1)
def prompts() -> dict[str, Prompt]:
    registry = default_registry()
    found = {spec.id: _of_agent(registry.get(spec.id)) for spec in registry.specs()}
    return found | {name: make() for name, make in OTHERS.items()}


# --------------------------------------------------------------------------- #
# Comparing and writing
# --------------------------------------------------------------------------- #
def problem(name: str, prompt: Prompt, stored: str | None) -> str:
    """What is wrong with the stored digests of a prompt, and what to do ("" when they fit)."""
    if stored == prompt.as_file():
        return ""
    run = "python -m tests.prompt_digests"
    before = _version(stored)
    if before is None:
        return f"{name}: no digests are stored for this prompt. Run: {run}"
    if before == prompt.version != NO_VERSION:
        return (
            f"{name}: the prompt changed, but its prompt_version is still {prompt.version!r}. "
            f"Runs and benchmarks record that number, so raise it in {prompt.source} (or undo "
            f"the change), then run: {run}. If the version was already raised since the last "
            f"release, run: {run} --unreleased"
        )
    return f"{name}: the prompt or its version changed. Run: {run}"


def _version(stored: str | None) -> str | None:
    """The version in a file, or ``None`` when there is none, as after a merge conflict."""
    try:
        return str(json.loads(stored or "")["version"])
    except (ValueError, KeyError):
        return None


def read(folder: Path, name: str) -> str | None:
    path = folder / f"{name}.json"
    return path.read_text(encoding="utf-8") if path.exists() else None


def update(found: Mapping[str, Prompt], folder: Path, *, unreleased: bool = False) -> list[str]:
    """Write what changed. Returns the prompts that need a new version first."""
    folder.mkdir(parents=True, exist_ok=True)
    refused = []
    for name, prompt in found.items():
        stored = read(folder, name)
        if stored == prompt.as_file():
            continue
        if _version(stored) == prompt.version != NO_VERSION and not unreleased:
            refused.append(problem(name, prompt, stored))
            continue
        (folder / f"{name}.json").write_text(prompt.as_file(), encoding="utf-8", newline="\n")
        print(f"wrote {name} (version {prompt.version})")
    for path in folder.glob("*.json"):
        if path.stem not in found:
            path.unlink()
            print(f"removed {path.stem}")
    return refused


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Update the digests of the prompts.")
    parser.add_argument("--show", metavar="AGENT", help="Print the prompts of one agent.")
    parser.add_argument(
        "--unreleased",
        action="store_true",
        help="Accept a change without a new version: it was raised since the last release.",
    )
    args = parser.parse_args(argv)
    if args.show:
        for name, text in prompts()[args.show].texts.items():
            print(f"===== {args.show}: {name}\n{text}\n")
        return 0
    refused = update(prompts(), FOLDER, unreleased=args.unreleased)
    for line in refused:
        print(line, file=sys.stderr)
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
