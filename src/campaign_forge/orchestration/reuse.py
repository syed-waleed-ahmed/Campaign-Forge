"""Which finished steps still hold: for a run that is resumed, and for a new run (ADR-051).

A **fingerprint** is what a step's result depends on: the agent, its critic, and what their
inputs say. An input counts with its content and not with its id, and only with the fields
that the agent declares (``InputSpec.fields``). The engine gives the agent nothing else, so
a field that is read without being declared is an error and not a stale result.

* A **resume** keeps a finished step while its fingerprint is the same.
* A **new run** also needs the same model and research tools (the *reuse key*), because it
  was asked for with the settings of today. It takes over results of earlier runs only
  while nothing before them runs again.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from ..agents.schemas import BRIEF_KIND, MODELS_BY_KIND
from ..config import AgentRoute
from ..core.agent import AgentSpec
from ..domain.artifacts import Artifact
from ..exceptions import ConfigurationError
from ..providers.profiles import FAKE
from ..providers.router import ProviderRouter
from ..tools.base import ToolBox
from .definition import StepDefinition
from .state import RunRecord, StepState, StepStatus


def visible(
    spec: AgentSpec, inputs: Mapping[str, Artifact], *, within: AgentSpec | None = None
) -> dict[str, Artifact]:
    """Those of ``inputs`` that ``spec`` takes, each with only the fields it declares.

    ``within`` is the agent whose work a critic judges. A critic that declares its fields
    sees only those that this agent read too: a text cannot be measured against a part of
    the brief that its writer never got.
    """
    limits = {item.name: item.fields for item in within.inputs} if within else {}
    seen: dict[str, Artifact] = {}
    for item in spec.inputs:
        if item.name not in inputs:
            continue
        artifact = inputs[item.name]
        if item.fields is not None:
            limit = limits.get(item.name)
            names = [name for name in item.fields if limit is None or name in limit]
            # A brief from before an optional field has no value for it, as if it were not set.
            data = {name: artifact.data.get(name) for name in names}
            artifact = artifact.model_copy(update={"data": data})
        seen[item.name] = artifact
    return seen


def fingerprint(
    step: StepDefinition,
    spec: AgentSpec,
    inputs: Mapping[str, Artifact],
    critic: AgentSpec | None = None,
) -> str:
    """A key for "this agent and this critic, with inputs that say this"."""
    payload: dict[str, Any] = {
        "agent": _identity(spec),
        "inputs": _contents(visible(spec, inputs)),
        "approval": step.approval,
    }
    if step.review is not None and critic is not None:
        payload["review"] = {
            "critic": _identity(critic),
            "inputs": _contents(visible(critic, inputs, within=spec)),
            "threshold": step.review.threshold,
            "max_revisions": step.review.max_revisions,
        }
    return _hash(payload)


#: Prompts that only lost the lines of the brief that their agent does not need (ADR-051),
#: each with the version before it. A result of the longer prompt is as good, so a paused run
#: keeps it. An entry is of no use any more when its prompt gets another version.
SAME_WORK_AS: Mapping[tuple[str, str], str] = {
    ("audience_research", "3"): "2",
    ("market_research", "3"): "2",
    ("competitor_research", "2"): "1",
    ("positioning", "2"): "1",
    ("marketing_strategist", "2"): "1",
    ("keyword_research", "2"): "1",
    ("seo_content_planner", "2"): "1",
    ("experiment_designer", "2"): "1",
}


def fingerprint_by_id(step: StepDefinition, spec: AgentSpec, inputs: Mapping[str, Artifact]) -> str:
    """The key of runs saved up to version 2.1, which are resumed with it (format 1)."""
    prompt = SAME_WORK_AS.get((spec.id, spec.prompt_version), spec.prompt_version)
    return _hash(
        {
            "step": step.model_dump(mode="json"),
            "agent": [spec.id, spec.version, prompt],
            "inputs": {name: inputs[name].id for name in sorted(inputs)},
        }
    )


def reuse_key(
    result: str,
    agent: AgentSpec,
    critic: AgentSpec | None,
    router: ProviderRouter,
    overrides: Mapping[str, AgentRoute],
    tools: ToolBox | None,
) -> str | None:
    """``result`` (a fingerprint) with the models and tools that the step would use now.

    The critic counts with the model that really judges, which is another one than the
    writer's where the provider has one (ADR-059). Whether the provider enforces the schema
    of an answer does not count: every answer meets the same contract, enforced or not, and
    the provider may refuse it in one call and not in the next (ADR-060). The tokens for
    reasoning, and those of a second try, depend on the model alone, which is in the key.

    ``None`` if an agent has no valid model: such a step can only fail.
    """
    settings = []
    writer: str | None = None
    for spec in (agent,) if critic is None else (agent, critic):
        override = overrides.get(spec.id)
        max_tokens = router.configured_max_tokens(spec.id, override) or spec.limits.max_tokens
        try:
            route = router.resolve(
                spec.id,
                model_class=spec.model_class,
                provider_preference=spec.provider,
                override=override,
                output_tokens=max_tokens,
                avoid_model=writer,
            )
        except ConfigurationError:
            return None
        writer = route.model
        found = tools.allowed(spec.allowed_tools) if tools is not None else []
        settings.append(
            [
                route.provider,
                route.model,
                route.temperature,
                max_tokens,
                sorted(tool.spec.id for tool in found),
            ]
        )
    return _hash({"result": result, "settings": settings})


def _identity(spec: AgentSpec) -> list[str]:
    return [spec.id, spec.version, spec.prompt_version]


def _contents(inputs: Mapping[str, Artifact]) -> dict[str, Any]:
    """What the inputs say, without who made them, when, and under which id."""
    parts = {"kind", "data", "claims", "evidence", "language"}
    contents = {
        name: artifact.model_dump(mode="json", include=parts) for name, artifact in inputs.items()
    }
    for content in contents.values():
        if content["kind"] == BRIEF_KIND:
            content["data"] = {
                name: comparable(name, value)
                for name, value in content["data"].items()
                if value not in (None, [])  # not set: the same as a brief without the field
            }
    return contents


def comparable(name: str, value: Any) -> Any:
    """A field of the brief as two briefs are compared: the order of the channels says nothing."""
    return sorted(channel.casefold() for channel in value) if name == "channels" else value


def _hash(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


@dataclass(frozen=True)
class Finished:
    """The result of a step of an earlier run."""

    #: The run that made it, which is not the one it was found in if that one took it over.
    run_id: str
    state: StepState
    artifact: Artifact
    review: Artifact | None

    @property
    def written_id(self) -> str:
        """The id of the result as the agent wrote it."""
        return self.state.generated_id or self.artifact.id


@dataclass(frozen=True)
class Reuse:
    """What a new run may take over, and how much of the workflow it is asked for."""

    finished: Mapping[str, Finished] = field(default_factory=dict)
    #: The text that a person made of a result, by the id of the result. The steps after it
    #: read this text: a price that was corrected by hand must not return in the ads.
    edits: Mapping[str, Artifact] = field(default_factory=dict)
    #: Run this step again, and of the others only what it needs. The rest is taken over
    #: where it still holds, and left out where it does not.
    only: str | None = None

    @classmethod
    def of(
        cls,
        runs: Iterable[RunRecord],
        *,
        edits: Mapping[str, Artifact] | None = None,
        only: str | None = None,
    ) -> Reuse:
        """From earlier runs, newest first: of two results for the same key, the first wins."""
        finished: dict[str, Finished] = {}
        edits = edits or {}
        for record in runs:
            for state in record.steps.values():
                found = _finished(record, state, edits)
                if found is not None and state.reuse_key is not None:
                    finished.setdefault(state.reuse_key, found)
        return cls(finished, edits, only)

    def take_over(self, step_id: str, key: str | None) -> tuple[StepState, list[Artifact]] | None:
        """The finished state for ``step_id`` with its artifacts, or ``None`` if it must run."""
        found = self.finished.get(key) if key is not None and step_id != self.only else None
        if found is None or not _meets_its_contract(found.artifact):
            return None
        written = found.written_id
        text = self.edits.get(written, found.artifact)
        edited = text.id != written
        state = found.state.model_copy(
            update={
                "step_id": step_id,
                "attempts": 0,
                "artifact_id": text.id,
                "generated_id": written if edited else None,
                "reused_from": found.run_id,
                "detail": f"taken over from {found.run_id}" + (", as edited" if edited else ""),
                "started_at": None,
            }
        )
        return state, [text, *([found.review] if found.review is not None else [])]


def _finished(
    record: RunRecord, state: StepState, edits: Mapping[str, Artifact]
) -> Finished | None:
    """The step's result if a later run may use it."""
    artifact = record.artifacts.get(state.artifact_id or "")
    if state.status is not StepStatus.SUCCEEDED or artifact is None:
        return None
    by = artifact.produced_by
    if by.provider == FAKE.name and by.fallback_from is not None:
        return None  # simulated text in a run that asked a model
    review = record.artifacts.get(state.review_artifact_id or "")
    found = Finished(state.reused_from or record.run_id, state, artifact, review)
    text = edits.get(found.written_id, artifact)
    if state.incomplete and text.id == found.written_id:
        return None  # nobody has completed it by hand either
    return found


def _meets_its_contract(artifact: Artifact) -> bool:
    """Whether today's version of the contract still accepts it."""
    model = MODELS_BY_KIND.get(artifact.kind)
    try:
        return model is None or artifact.as_model(model) is not None
    except ValidationError:
        return False
