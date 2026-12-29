"""Contracts of the strategy agents: positioning, marketing plan, funnel and growth ideas."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, ValidationInfo, model_validator

from ...domain.brief import MAX_DURATION_WEEKS, Budget, money
from ...models import MAX_CHANNELS
from ..fields import (
    ByCode,
    FieldProblems,
    Long,
    Short,
    Text,
    bullets,
    cell,
    clip,
    context_of,
    prose,
    unless_from_model,
)

POSITIONING_KIND = "strategy.positioning@1"
PLAN_KIND = "strategy.plan@1"
FUNNEL_KIND = "strategy.funnel@1"
GROWTH_KIND = "strategy.growth@1"


class MessagingPillar(BaseModel):
    name: Short
    message: Text
    proof_points_needed: list[Text] = Field(default_factory=list, max_length=4)


class BenefitRung(BaseModel):
    feature: Text
    benefit: Text
    emotional_payoff: Text


class Positioning(BaseModel):
    positioning_statement: Long
    value_propositions: list[Text] = Field(min_length=2, max_length=4)
    messaging_pillars: list[MessagingPillar] = Field(min_length=2, max_length=4)
    benefit_ladder: list[BenefitRung] = Field(min_length=1, max_length=5)
    differentiators: list[Text] = Field(min_length=1, max_length=5)

    def digest(self) -> str:
        lines = [f"Positioning: {clip(self.positioning_statement, 300)}"]
        lines.extend(f"- Value proposition: {clip(v, 140)}" for v in self.value_propositions)
        lines.extend(f"- Pillar {p.name}: {clip(p.message, 140)}" for p in self.messaging_pillars)
        return "\n".join(lines)

    def to_markdown(self) -> str:
        pillars = "\n".join(
            f"| {cell(p.name)} | {cell(p.message)} | "
            f"{cell('; '.join(p.proof_points_needed)) or '-'} |"
            for p in self.messaging_pillars
        )
        ladder = "\n".join(
            f"| {cell(r.feature)} | {cell(r.benefit)} | {cell(r.emotional_payoff)} |"
            for r in self.benefit_ladder
        )
        return (
            f"{prose(self.positioning_statement)}\n\n"
            f"**Value propositions:**\n{bullets(self.value_propositions)}\n\n"
            "| Pillar | Message | Proof still needed |\n| --- | --- | --- |\n"
            f"{pillars}\n\n"
            "| Feature | Benefit | What it means to people |\n| --- | --- | --- |\n"
            f"{ladder}\n\n**Differentiators:**\n{bullets(self.differentiators)}"
        )


class ChannelPlan(BaseModel):
    channel: Short
    role: Text
    weight: int = Field(ge=1, le=10)
    kpis: list[Text] = Field(min_length=1, max_length=4)
    share_percent: ByCode[int | None] = Field(default=None, ge=0, le=100)
    #: Money the channel needs compared with the others (0: none). Only with a budget, so only
    #: :class:`BudgetedPlan` asks for it.
    budget_weight: ByCode[int | None] = Field(default=None, ge=0, le=10)
    #: Computed by code from the weights and the budget of the brief.
    budget_amount: ByCode[int | None] = None


class Phase(BaseModel):
    name: Short
    weeks: int = Field(ge=1, le=MAX_DURATION_WEEKS)
    focus: Text
    activities: list[Text] = Field(min_length=1, max_length=6)


def allocate_shares(weights: list[int], total: int = 100) -> list[int]:
    """Whole parts of ``total``, proportional to ``weights``, that sum to exactly ``total``.

    Uses the largest-remainder method. ADR-011: the model proposes relative
    weights; code does the arithmetic.
    """
    whole = sum(weights)
    raw = [w * total / whole for w in weights]
    shares = [int(r) for r in raw]
    order = sorted(range(len(raw)), key=lambda i: (raw[i] - shares[i], -i), reverse=True)
    for i in order[: total - sum(shares)]:
        shares[i] += 1
    return shares


class MarketingPlan(BaseModel):
    objectives: list[Text] = Field(min_length=1, max_length=4)
    kpis: list[Text] = Field(min_length=1, max_length=6)
    # As many channels as a brief may list (the model cannot be asked to drop any).
    channels: list[ChannelPlan] = Field(min_length=1, max_length=MAX_CHANNELS)
    phases: list[Phase] = Field(min_length=1, max_length=4)
    #: The budget of the brief, set by code. A model can neither set nor change it.
    budget: Annotated[ByCode[Budget | None], BeforeValidator(unless_from_model)] = None

    @model_validator(mode="after")
    def _derive(self, info: ValidationInfo) -> MarketingPlan:
        names = [c.channel.casefold() for c in self.channels]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise FieldProblems(
                f"each channel must appear once; duplicated: {', '.join(duplicates)}",
                [
                    (f"channels.{index}.channel", "each channel may appear only once")
                    for index, name in enumerate(names)
                    if name in names[:index]
                ],
            )
        for channel, share in zip(
            self.channels, allocate_shares([c.weight for c in self.channels]), strict=True
        ):
            channel.share_percent = share
        brief = context_of(info)
        duration = brief.get("duration_weeks")
        if duration and self.total_weeks != duration:
            raise ValueError(
                f"the phases add up to {self.total_weeks} week(s), but the campaign lasts "
                f"{duration}"
            )
        self.budget = brief.get("budget") or self.budget
        self._divide_budget()
        return self

    def _divide_budget(self) -> None:
        weights = [c.budget_weight for c in self.channels]
        if self.budget is None:
            for channel in self.channels:
                channel.budget_weight = channel.budget_amount = None
            return
        given = [w for w in weights if w is not None]
        if len(given) < len(weights) or not any(given):
            problem = (
                "give every channel a budget_weight from 0 (it costs nothing) to 10, and at "
                "least one of them more than 0"
            )
            wrong = [n for n, w in enumerate(weights) if w is None or not any(given)]
            raise FieldProblems(problem, [(f"channels.{n}.budget_weight", problem) for n in wrong])
        for channel, amount in zip(
            self.channels, allocate_shares(given, self.budget.amount), strict=True
        ):
            channel.budget_amount = amount

    def _money(self, channel: ChannelPlan) -> str:
        if self.budget is None or channel.budget_amount is None:
            return ""
        return money(channel.budget_amount, self.budget.currency)

    @property
    def total_weeks(self) -> int:
        return sum(p.weeks for p in self.phases)

    def digest(self) -> str:
        lines = ["Objectives: " + "; ".join(clip(o, 100) for o in self.objectives)]
        lines.extend(
            f"- {c.channel}: {c.share_percent}% of effort"
            f"{f', {self._money(c)}' if self.budget else ''} ({clip(c.role, 100)})"
            for c in self.channels
        )
        if self.budget:
            lines.append(f"Budget: {self.budget} for the whole campaign")
        lines.append(f"Timeline: {self.total_weeks} weeks in {len(self.phases)} phase(s)")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {cell(c.channel)} | {c.share_percent}% | "
            f"{f'{self._money(c)} | ' if self.budget else ''}{cell(c.role)} | "
            f"{cell('; '.join(c.kpis))} |"
            for c in self.channels
        )
        budget = f"**Budget:** {self.budget} for the whole campaign\n\n" if self.budget else ""
        two_shares = (
            "\n\nEffort is work and not money: a channel can take a large share of it and cost "
            "nothing."
        )
        phases = "\n".join(
            f"{i}. **{cell(p.name)}** ({p.weeks} wk): {cell(p.focus)}\n"
            + "\n".join(f"   - {cell(a)}" for a in p.activities)
            for i, p in enumerate(self.phases, 1)
        )
        return (
            f"**Objectives:**\n{bullets(self.objectives)}\n\n**KPIs:**\n{bullets(self.kpis)}\n\n"
            f"{budget}| Channel | Share of effort | {'Budget | ' if self.budget else ''}Role | "
            f"KPIs |\n| --- | --- | --- | --- |{' --- |' if self.budget else ''}\n"
            f"{rows}{two_shares if self.budget else ''}\n\n**Phases:**\n\n{phases}"
        )


class _BudgetedChannel(ChannelPlan):
    budget_weight: int | None = Field(ge=0, le=10)


class BudgetedPlan(MarketingPlan):
    """The plan as a model is asked for it when the brief has a budget. Without one, the
    question must not name the field (the example in the prompt does not either)."""

    channels: list[_BudgetedChannel] = Field(min_length=1, max_length=MAX_CHANNELS)  # type: ignore[assignment]


class FunnelStage(BaseModel):
    name: Short
    goal: Text
    content: list[Short] = Field(min_length=1, max_length=5)
    conversion_point: Short
    metric: Short


class LeadMagnet(BaseModel):
    title: Short
    format: Short
    promise: Text
    stage: Short


class FunnelPlan(BaseModel):
    stages: list[FunnelStage] = Field(min_length=3, max_length=6)
    lead_magnets: list[LeadMagnet] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def _magnets_name_real_stages(self) -> FunnelPlan:
        names = {s.name.casefold() for s in self.stages}
        for magnet in self.lead_magnets:
            if magnet.stage.casefold() not in names:
                known = ", ".join(s.name for s in self.stages)
                raise ValueError(
                    f"lead magnet {magnet.title!r} names stage {magnet.stage!r}, which is not "
                    f"one of the funnel's stages ({known})"
                )
        return self

    def digest(self) -> str:
        stages = " > ".join(s.name for s in self.stages)
        return f"Funnel: {stages}; {len(self.lead_magnets)} lead magnet(s)"

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {cell(s.name)} | {cell(s.goal)} | {cell('; '.join(s.content))} | "
            f"{cell(s.conversion_point)} | {cell(s.metric)} |"
            for s in self.stages
        )
        magnets = "\n".join(
            f"- **{m.title}** ({m.format}, {m.stage}): {m.promise}" for m in self.lead_magnets
        )
        return (
            "| Stage | Goal | Content | Conversion point | Metric |\n"
            "| --- | --- | --- | --- | --- |\n" + rows + f"\n\n**Lead magnets:**\n{magnets}"
        )


class GrowthIdea(BaseModel):
    name: Short
    hypothesis: Text
    channel: Short
    impact: int = Field(ge=1, le=10)
    confidence: int = Field(ge=1, le=10)
    ease: int = Field(ge=1, le=10)
    #: Computed by code: the mean of impact, confidence and ease.
    ice: ByCode[float] = 0.0


class GrowthBacklog(BaseModel):
    """Experiment ideas ranked by ICE. The model rates; code scores and ranks."""

    ideas: list[GrowthIdea] = Field(min_length=3, max_length=10)

    @model_validator(mode="after")
    def _score_and_rank(self) -> GrowthBacklog:
        for idea in self.ideas:
            idea.ice = round((idea.impact + idea.confidence + idea.ease) / 3, 2)
        self.ideas.sort(key=lambda i: (-i.ice, i.name.casefold()))
        return self

    def digest(self) -> str:
        top = "; ".join(f"{i.name} (ICE {i.ice:.1f})" for i in self.ideas[:3])
        return f"{len(self.ideas)} growth ideas; top: {top}"

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {n} | {cell(i.name)} | {cell(i.channel)} | {i.impact} | {i.confidence} | "
            f"{i.ease} | {i.ice:.2f} |"
            for n, i in enumerate(self.ideas, start=1)
        )
        hypotheses = "\n".join(f"- **{i.name}:** {i.hypothesis}" for i in self.ideas)
        return (
            "| Rank | Idea | Channel | Impact | Confidence | Ease | ICE |\n"
            "| --- | --- | --- | --- | --- | --- | --- |\n" + rows + f"\n\n{hypotheses}"
        )
