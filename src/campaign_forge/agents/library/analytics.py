"""Analytics agents: campaign performance, experiments and conversion advice.

The model interprets; code computes (ADR-011). Rates and costs, experiment sample sizes and the
conversion checklist are never written by a model. ``performance_analyst`` works only from the
user's own data and refuses without it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from ...core.agent import AgentCategory, AgentOutput, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.sources import SOURCES_KIND, SourceBundle
from ...exceptions import AgentError
from ...providers.base import CompletionRequest, ModelClass
from ...security.untrusted import frame_untrusted, with_untrusted_policy
from ..fields import ChecklistItem, checklist_score, checklist_text
from ..schemas import (
    BRIEF_KIND,
    CRO_KIND,
    EXPERIMENTS_KIND,
    LANDING_KIND,
    PERFORMANCE_KIND,
    CroAdvice,
    CroRecommendations,
    ExperimentPlan,
    LandingPage,
    PerformanceNarrative,
    PerformanceReport,
    parse_performance_csv,
    totals,
)
from .common import (
    BRIEF_WITH_CHANNELS,
    OPTIONAL_BRIEF,
    StructuredAgent,
    agent_output,
    context,
    framed_brief,
    make_spec,
)

_DATA = InputSpec(name="sources", kind=SOURCES_KIND)
_PERFORMANCE = InputSpec(name="performance", kind=PERFORMANCE_KIND, required=False)
_LANDING = InputSpec(name="landing", kind=LANDING_KIND)
#: Workflows bind the brief, but the landing page already says all that the advisor needs.
_UNREAD_BRIEF = InputSpec(name="brief", kind=BRIEF_KIND, required=False, fields=())
_OPTIONAL_LANDING = InputSpec(name="landing", kind=LANDING_KIND, required=False)


class PerformanceAnalystAgent:
    """Metrics from the user's CSV, computed by code; the model writes only the narrative."""

    spec = make_spec(
        "performance_analyst",
        "Performance analyst",
        "Computes CTR, CVR, CPC, CPA and ROAS from your CSV and explains them; needs data.",
        category=AgentCategory.ANALYTICS,
        inputs=(_DATA, OPTIONAL_BRIEF),
        output_kind=PERFORMANCE_KIND,
        capabilities=("campaign_analytics", "performance_review"),
        rubric=("accuracy", "actionability"),
        max_tokens=900,
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        bundle = inputs["sources"].as_model(SourceBundle)
        rows = None
        source = ""
        problems = []
        for document in bundle.documents:
            try:
                rows = parse_performance_csv(document.content, document.notation)
                source = document.label
                break
            except ValueError as exc:
                problems.append(f"{document.name}: {exc}")
        if rows is None:
            raise AgentError(
                self.spec.id,
                "needs performance data: a CSV with channel, impressions, clicks, conversions "
                "and spend columns (revenue optional). " + "; ".join(problems),
            )
        total = totals(rows)
        draft = PerformanceReport(
            source=source, rows=rows, total=total, summary="", insights=[], recommendations=[]
        )
        brief_block = f"Campaign brief:\n{framed_brief(inputs)}\n\n" if "brief" in inputs else ""
        system = with_untrusted_policy(
            "You are a marketing analyst. You interpret metrics that have already been "
            "computed, cite only those numbers, and never calculate new ones. Respond with one "
            "JSON object."
        )
        user = (
            f"{brief_block}Computed metrics:\n"
            f"{frame_untrusted(draft.to_markdown(), label='computed metrics')}\n\n"
            "Task: write a short summary, 2-4 insights and 2-4 recommendations. Use only the "
            "numbers in the table.\n\n"
            'Return ONLY a JSON object: {"summary": "...", "insights": ["..."], '
            '"recommendations": ["..."]}'
        )
        result = ctx.complete_structured(
            self.spec, CompletionRequest.from_prompts(system, user), PerformanceNarrative
        )
        narrative = result.value
        report = draft.model_copy(
            update={
                "summary": narrative.summary,
                "insights": list(narrative.insights),
                "recommendations": list(narrative.recommendations),
            }
        )
        return agent_output(self.spec, report, result.responses, notes=(report.digest(),))


class ExperimentDesignerAgent(StructuredAgent):
    spec = make_spec(
        "experiment_designer",
        "Experiment designer",
        "A/B tests with hypotheses, variants and a primary metric; code computes the sample "
        "size, and baselines are labeled assumptions unless measured.",
        category=AgentCategory.ANALYTICS,
        inputs=(BRIEF_WITH_CHANNELS, _PERFORMANCE, _OPTIONAL_LANDING),
        output_kind=EXPERIMENTS_KIND,
        capabilities=("ab_testing", "experiment_design", "sample_size"),
        rubric=("on_brief", "actionability", "rigor"),
        max_tokens=900,
        prompt_version="2",
    )
    output_model: ClassVar[type[ExperimentPlan]] = ExperimentPlan
    role = (
        "You are an experimentation specialist. Each test changes one thing, has a single "
        "primary metric, and states a realistic baseline and minimum detectable effect."
    )
    shape = (
        '{"experiments": [{"name": "...", "hypothesis": "...", "control": "...", '
        '"variant": "...", "primary_metric": "conversion rate", "baseline_rate": 0.03, '
        '"minimum_detectable_effect": 0.15}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{context(inputs, 'performance', 'landing')}\n\n"
            "Task: design 2-3 A/B tests for this campaign. For each, give the hypothesis, the "
            "control and the variant (one change), a primary metric (a click-through or "
            "conversion rate), the baseline rate as a decimal and the smallest relative lift "
            "worth detecting as a decimal. Do not compute sample sizes."
        )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        rates: dict[str, float] = {}
        if "performance" in inputs:
            total = inputs["performance"].as_model(PerformanceReport).total
            rates = {k: v for k, v in (("ctr", total.ctr), ("cvr", total.cvr)) if v is not None}
        # Always pass the key: code, not the model, decides which baselines are measured.
        return self.produce(inputs, ctx, validation_context={"measured_rates": rates})

    def notes(self, value: Any) -> tuple[str, ...]:
        return (f"baselines {value.baseline_source}; {value.digest()}",)


def cro_checks(page: LandingPage) -> list[ChecklistItem]:
    """A conversion checklist for a landing page, computed by code."""
    placeholders = [p for p in page.proof if p.text.startswith("[")]
    return [
        ChecklistItem(
            name="headline_length",
            passed=len(page.headline) <= 60,
            detail=f"{len(page.headline)} characters (aim for 60 or fewer)",
        ),
        ChecklistItem(
            name="specific_cta",
            passed=len(page.cta_button.split()) >= 2,
            detail=f"button {page.cta_button!r} (two or more words say what happens)",
        ),
        ChecklistItem(
            name="benefits",
            passed=len(page.benefits) >= 3,
            detail=f"{len(page.benefits)} benefits (aim for 3 or more)",
        ),
        ChecklistItem(
            name="proof_supplied",
            passed=not placeholders,
            detail=f"{len(placeholders)} proof placeholder(s) still to fill"
            if placeholders
            else "proof is filled in",
        ),
        ChecklistItem(
            name="objections_answered",
            passed=len(page.faq) >= 3,
            detail=f"{len(page.faq)} FAQs (aim for 3 or more)",
        ),
        ChecklistItem(
            name="subheadline_supports",
            passed=len(page.subheadline.split()) <= 30,
            detail=f"{len(page.subheadline.split())} words (aim for 30 or fewer)",
        ),
    ]


class CroAdvisorAgent:
    spec = make_spec(
        "cro_advisor",
        "CRO advisor",
        "Conversion recommendations for a landing page: a checklist computed by code, plus "
        "prioritised changes.",
        category=AgentCategory.ANALYTICS,
        inputs=(_LANDING, _UNREAD_BRIEF),
        output_kind=CRO_KIND,
        capabilities=("conversion_optimization", "landing_page_review"),
        rubric=("actionability", "accuracy"),
        max_tokens=700,
        model_class=ModelClass.SMALL,
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        page = inputs["landing"].as_model(LandingPage)
        checks = cro_checks(page)
        system = with_untrusted_policy(
            "You are a conversion-rate optimisation consultant. You recommend specific, "
            "testable changes. Respond with one JSON object."
        )
        user = (
            f"Landing page:\n{frame_untrusted(page.to_markdown(), label='landing page')}\n\n"
            f"Automated checklist:\n{checklist_text(checks)}\n\n"
            "Task: recommend 2-5 specific changes, each with the reason and its likely impact "
            "(high, medium or low), starting with the failed checks.\n\n"
            'Return ONLY a JSON object: {"recommendations": [{"change": "...", "reason": "...", '
            '"impact": "high"}]}'
        )
        result = ctx.complete_structured(
            self.spec, CompletionRequest.from_prompts(system, user), CroRecommendations
        )
        advice = CroAdvice(
            checks=checks,
            score=checklist_score(checks),
            recommendations=list(result.value.recommendations),
        )
        return agent_output(self.spec, advice, result.responses, notes=(advice.digest(),))
