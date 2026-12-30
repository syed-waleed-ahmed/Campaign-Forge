"""Planners: choose a workflow template and its optional steps for a brief.

Planning is constrained (ADR-002). A plan can only:

* pick a registered template;
* disable some of that template's *optional* steps.

It can never invent steps, agents or loops.

* :class:`RuleBasedPlanner` is deterministic and works offline. It is the default.
* :class:`LLMPlanner` asks a model for a structured proposal, validates it against
  what it offered, and falls back to the rule-based plan on any problem. The fallback
  is always recorded in the plan's rationale.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from ..agents.library import PlannerAgent
from ..agents.schemas import BRIEF_KIND
from ..agents.schemas.planning import (
    WORKFLOW_OPTIONS_INPUT,
    WORKFLOW_OPTIONS_KIND,
    PlanProposal,
    WorkflowOption,
    WorkflowOptions,
)
from ..core.agent import visible
from ..core.context import RunContext
from ..domain.artifacts import Artifact, ProducedBy
from ..exceptions import CampaignForgeError, ConfigurationError
from ..logging_config import get_logger
from ..models import CampaignBrief
from ..providers.router import ProviderRouter
from .definition import WorkflowDefinition
from .templates import BUILTIN_TEMPLATES, DEFAULT_TEMPLATE, TemplateInfo


@dataclass(frozen=True)
class ExecutionPlan:
    """A validated choice of workflow, with a human-readable rationale."""

    definition: WorkflowDefinition
    rationale: tuple[str, ...] = field(default_factory=tuple)
    planner: str = "rules"


def workflow_options(definitions: Iterable[WorkflowDefinition]) -> WorkflowOptions:
    """What the planner reads about each workflow.

    A step with a condition is not offered: the workflow leaves it out itself when it is not
    needed, for example the emails of a campaign without that channel.
    """
    return WorkflowOptions(
        workflows=tuple(
            WorkflowOption(
                id=definition.id,
                name=definition.name,
                description=definition.description,
                optional_steps=tuple(s.id for s in definition.steps if s.optional and not s.when),
            )
            for definition in definitions
        )
    )


def _apply(
    info: TemplateInfo, disabled: list[str], rationale: list[str], planner: str
) -> ExecutionPlan:
    definition = info.build()
    optional = {s.id for s in definition.steps if s.optional}
    invalid = sorted(set(disabled) - optional)
    if invalid:
        raise ConfigurationError(
            f"Only optional steps can be disabled; refused: {', '.join(invalid)}."
        )
    if disabled:
        definition = definition.with_disabled(disabled)
        rationale.append("disabled optional steps: " + ", ".join(sorted(disabled)))
    return ExecutionPlan(definition=definition, rationale=tuple(rationale), planner=planner)


class RuleBasedPlanner:
    """Deterministic planning: an explicit template, else the default."""

    def __init__(self, templates: Mapping[str, TemplateInfo] = BUILTIN_TEMPLATES) -> None:
        self._templates = templates

    def plan(
        self,
        brief: CampaignBrief,
        *,
        template: str | None = None,
        disabled_steps: list[str] | None = None,
    ) -> ExecutionPlan:
        name = template or DEFAULT_TEMPLATE
        info = self._templates.get(name)
        if info is None:
            known = ", ".join(sorted(self._templates))
            raise ConfigurationError(f"Unknown workflow {name!r}. Known: {known}.")
        reason = "template requested explicitly" if template else "default template"
        return _apply(info, list(disabled_steps or []), [f"{info.id}: {reason}"], "rules")


class LLMPlanner:
    """Model-assisted planning that can only choose among validated options."""

    def __init__(
        self,
        router: ProviderRouter,
        templates: Mapping[str, TemplateInfo] = BUILTIN_TEMPLATES,
        *,
        fallback: RuleBasedPlanner | None = None,
    ) -> None:
        self._router = router
        self._templates = templates
        self._fallback = fallback or RuleBasedPlanner(templates)
        self._log = get_logger("planner")

    def plan(self, brief: CampaignBrief) -> ExecutionPlan:
        try:
            # Only a brief is known here, so a template that needs more could not start.
            built = {name: info.build() for name, info in self._templates.items()}
            offered = {name: d for name, d in built.items() if set(d.inputs) <= {"brief"}}
            proposal = self._propose(brief, offered.values())
            # A model can also name a template that it knows from elsewhere.
            if proposal.template not in offered:
                raise ConfigurationError(
                    f"proposed a template that was not offered: {proposal.template!r}"
                )
            # Nor a step: one with a condition is the workflow's own to leave out.
            (option,) = workflow_options([offered[proposal.template]]).workflows
            unasked = sorted(set(proposal.disabled_steps) - set(option.optional_steps))
            if unasked:
                raise ConfigurationError(
                    f"proposed to leave out steps that were not offered: {', '.join(unasked)}"
                )
            info = self._templates[proposal.template]
            rationale = [f"{info.id}: chosen by planner model"]
            if proposal.rationale:
                rationale.append(proposal.rationale)
            return _apply(info, proposal.disabled_steps, rationale, "llm")
        except CampaignForgeError as exc:
            self._log.warning("LLM planner failed (%s); using rule-based plan.", exc)
            plan = self._fallback.plan(brief)
            return ExecutionPlan(
                definition=plan.definition,
                rationale=(*plan.rationale, f"LLM planner unavailable: {exc}"),
                planner="rules (fallback)",
            )

    def _propose(self, brief: CampaignBrief, offered: Iterable[WorkflowDefinition]) -> PlanProposal:
        options = workflow_options(offered)
        user = ProducedBy(agent_id="user")
        inputs = {
            "brief": Artifact.from_model(BRIEF_KIND, brief, produced_by=user),
            WORKFLOW_OPTIONS_INPUT: Artifact.from_model(
                WORKFLOW_OPTIONS_KIND, options, produced_by=user
            ),
        }
        output = PlannerAgent().run(
            visible(PlannerAgent.spec, inputs), RunContext.create(self._router)
        )
        return output.artifact.as_model(PlanProposal)
