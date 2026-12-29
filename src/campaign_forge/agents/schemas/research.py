"""Contracts of the research agents: audience, market and competitors.

A finding that claims an external source must cite evidence the run retrieved.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationInfo, model_validator

from ...domain.provenance import Basis, Claim
from ..fields import Long, Short, Text, bullets, cell, clip, context_of, prose

AUDIENCE_KIND = "research.audience@1"
MARKET_KIND = "research.market@1"
COMPETITORS_KIND = "research.competitors@1"


class Finding(BaseModel):
    """One research statement, its basis, and the evidence it cites.

    An ``external_source`` finding must cite evidence ids. When the agent passes
    the ids it actually retrieved as validation context, every cited id must be
    one of them. An invented citation is therefore a validation error, which the
    repair loop sends back to the model. With no evidence in context (assumptions
    mode), external findings are impossible.
    """

    statement: Text
    basis: Literal["user_provided", "model_assumption", "external_source"] = "model_assumption"
    evidence_ids: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def _citations(self, info: ValidationInfo) -> Finding:
        if self.basis == "external_source" and not self.evidence_ids:
            raise ValueError("an external_source finding must cite evidence_ids")
        known = context_of(info).get("evidence_ids")
        if known is not None:
            unknown = [e for e in self.evidence_ids if e not in known]
            if unknown:
                raise ValueError(
                    f"unknown evidence ids {unknown}; cite only the [ev-...] ids listed in the "
                    "evidence (or use basis model_assumption with no ids)"
                )
        return self

    def to_claim(self) -> Claim:
        return Claim(
            statement=self.statement, basis=Basis(self.basis), evidence_ids=tuple(self.evidence_ids)
        )

    def labeled(self) -> str:
        """The statement with what it rests on, as the reader must judge it."""
        cited = f": {', '.join(self.evidence_ids)}" if self.evidence_ids else ""
        return f"{self.statement} _({self.basis.replace('_', ' ')}{cited})_"


def _findings(items: list[Finding]) -> str:
    return bullets(f.labeled() for f in items)


class ResearchPlan(BaseModel):
    """The search queries a research agent proposes (executed by code, not the model)."""

    queries: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
    ] = Field(min_length=1, max_length=3)


class Persona(BaseModel):
    name: Short
    description: Text
    motivations: list[Text] = Field(min_length=1, max_length=5)
    pain_points: list[Text] = Field(min_length=1, max_length=5)
    objections: list[Text] = Field(default_factory=list, max_length=5)
    preferred_channels: list[Short] = Field(default_factory=list, max_length=6)


class AudienceResearch(BaseModel):
    summary: Long
    personas: list[Persona] = Field(min_length=1, max_length=4)
    insights: list[Finding] = Field(min_length=1, max_length=8)

    def claims(self) -> tuple[Claim, ...]:
        return tuple(f.to_claim() for f in self.insights)

    def digest(self) -> str:
        lines = [f"Audience summary: {clip(self.summary, 300)}"]
        for p in self.personas:
            lines.append(
                f"- Persona {p.name}: {clip(p.description, 120)} Pain points: "
                + "; ".join(clip(x, 60) for x in p.pain_points[:3])
            )
        lines.extend(f"- Insight ({f.basis}): {clip(f.statement, 140)}" for f in self.insights[:5])
        return "\n".join(lines)

    def to_markdown(self) -> str:
        parts = [prose(self.summary)]
        for p in self.personas:
            parts.append(
                f"### {cell(p.name)}\n\n{prose(p.description)}\n\n"
                f"**Motivations:**\n{bullets(p.motivations)}\n\n"
                f"**Pain points:**\n{bullets(p.pain_points)}\n\n"
                f"**Objections:**\n{bullets(p.objections)}\n\n"
                f"**Preferred channels:** {', '.join(p.preferred_channels) or '(none)'}"
            )
        parts.append(f"### Insights\n\n{_findings(self.insights)}")
        return "\n\n".join(parts)


class MarketResearch(BaseModel):
    category_summary: Long
    trends: list[Finding] = Field(min_length=1, max_length=6)
    competitor_angles: list[Finding] = Field(default_factory=list, max_length=5)
    positioning_angles: list[Text] = Field(min_length=2, max_length=5)

    def claims(self) -> tuple[Claim, ...]:
        return tuple(f.to_claim() for f in (*self.trends, *self.competitor_angles))

    def digest(self) -> str:
        lines = [f"Market: {clip(self.category_summary, 300)}"]
        lines.extend(f"- Trend ({t.basis}): {clip(t.statement, 140)}" for t in self.trends[:4])
        lines.extend(f"- Angle: {clip(a, 140)}" for a in self.positioning_angles)
        return "\n".join(lines)

    def to_markdown(self) -> str:
        return (
            f"{prose(self.category_summary)}\n\n**Trends:**\n{_findings(self.trends)}\n\n"
            f"**Competitor angles:**\n{_findings(self.competitor_angles)}\n\n"
            f"**Positioning angles:**\n{bullets(self.positioning_angles)}"
        )


class CompetitorProfile(BaseModel):
    name: Short
    summary: Text
    positioning: Finding
    strengths: list[Finding] = Field(default_factory=list, max_length=4)
    weaknesses: list[Finding] = Field(default_factory=list, max_length=4)


class CompetitorResearch(BaseModel):
    """Competitor profiles; only competitors named in the reference material are allowed."""

    competitors: list[CompetitorProfile] = Field(default_factory=list, max_length=5)
    opportunities: list[Finding] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def _named_competitors_only(self, info: ValidationInfo) -> CompetitorResearch:
        reference = context_of(info).get("reference_text")
        if reference is None:
            return self
        invented = [c.name for c in self.competitors if c.name.casefold() not in reference]
        if invented:
            raise ValueError(
                f"competitors {invented} are not named in the brief, the user's sources or the "
                "evidence; remove them (an empty competitors list is fine)"
            )
        return self

    def claims(self) -> tuple[Claim, ...]:
        findings = [
            f for c in self.competitors for f in (c.positioning, *c.strengths, *c.weaknesses)
        ]
        return tuple(f.to_claim() for f in (*findings, *self.opportunities))

    def digest(self) -> str:
        if not self.competitors:
            lines = ["No named competitors were found in the brief, sources or evidence."]
        else:
            lines = [f"- {c.name}: {clip(c.positioning.statement, 140)}" for c in self.competitors]
        lines.extend(f"- Opportunity: {clip(o.statement, 140)}" for o in self.opportunities)
        return "\n".join(lines)

    def to_markdown(self) -> str:
        if not self.competitors:
            table = "_No named competitors were found in the brief, sources or evidence._"
        else:
            rows = "\n".join(
                f"| {cell(c.name)} | {cell(c.summary)} | {cell(c.positioning.labeled())} | "
                f"{cell('; '.join(s.labeled() for s in c.strengths)) or '-'} | "
                f"{cell('; '.join(w.labeled() for w in c.weaknesses)) or '-'} |"
                for c in self.competitors
            )
            table = (
                "| Competitor | Summary | Positioning | Strengths | Weaknesses |\n"
                "| --- | --- | --- | --- | --- |\n" + rows
            )
        return f"{table}\n\n**Opportunities:**\n{_findings(self.opportunities)}"
