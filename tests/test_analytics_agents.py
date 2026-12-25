"""Performance, experiments and CRO: every number is computed by code."""

from __future__ import annotations

import pytest

from campaign_forge.agents.library import (
    CroAdvisorAgent,
    ExperimentDesignerAgent,
    PerformanceAnalystAgent,
)
from campaign_forge.agents.schemas import (
    BRIEF_KIND,
    LANDING_KIND,
    PERFORMANCE_KIND,
    CroAdvice,
    ExperimentPlan,
    LandingPage,
    PerformanceReport,
    parse_performance_csv,
    sample_size,
    totals,
)
from campaign_forge.domain.sources import SourceBundle, SourceDocument
from campaign_forge.exceptions import AgentError
from campaign_forge.orchestration import get_template
from campaign_forge.orchestration.factory import simulated_engine

from .agent_helpers import BRIEF, PERFORMANCE_CSV, artifact, offline_answer, run_context, sources_of


def test_performance_csv_metrics_are_computed_by_code() -> None:
    rows = parse_performance_csv(PERFORMANCE_CSV)
    instagram, email = rows
    assert (instagram.ctr, instagram.cvr, instagram.cpc, instagram.cpa) == (
        0.025,
        0.04,
        0.482,
        12.05,
    )
    assert instagram.roas == pytest.approx(4.9793) and email.roas is None  # no spend
    total = totals(rows)
    assert (total.clicks, total.spend, total.revenue) == (650, 120.5, 2100.0)
    no_revenue = parse_performance_csv("campaign,impr,clicks,leads,cost\nA,100,10,1,5")
    assert totals(no_revenue).revenue is None and no_revenue[0].cpa == 5.0
    with pytest.raises(ValueError, match="missing column"):
        parse_performance_csv("channel,clicks\nA,1")
    with pytest.raises(ValueError, match="row 2"):
        parse_performance_csv("channel,impressions,clicks,conversions,spend\nA,x,1,1,1")
    with pytest.raises(ValueError, match="no data rows"):
        parse_performance_csv("channel,impressions,clicks,conversions,spend\n")


def test_performance_analyst_uses_only_user_data() -> None:
    ctx, fake = run_context()
    sources = sources_of(("notes.md", "no table here"), ("ads.csv", PERFORMANCE_CSV))
    output = PerformanceAnalystAgent().run({"sources": sources}, ctx)
    report = output.artifact.as_model(PerformanceReport)
    assert report.source == "ads.csv" and report.total.conversions == 40
    assert "| Total |" in report.to_markdown() and report.recommendations
    assert "BEGIN UNTRUSTED DATA: computed metrics" in fake.requests[0].messages[1].content
    with pytest.raises(AgentError, match="needs performance data"):
        PerformanceAnalystAgent().run(
            {"sources": sources_of(("notes.md", "words"))}, run_context()[0]
        )


def test_sample_sizes_are_computed_and_baselines_say_where_they_come_from() -> None:
    assert sample_size(0.03, 0.2) == 13914  # two-sided, alpha 0.05, power 0.8
    assert sample_size(0.1, 0.1) == 14751
    raw = offline_answer("experiment_designer")
    assumed = ExperimentPlan.model_validate(raw, context={"measured_rates": {}})
    assert assumed.baseline_source == "assumed" and len(assumed.claims()) == 2
    measured = ExperimentPlan.model_validate(
        raw, context={"measured_rates": {"ctr": 0.05, "cvr": 0.04}}
    )
    assert measured.baseline_source == "measured" and measured.claims() == ()
    assert [e.baseline_rate for e in measured.experiments] == [0.04, 0.05]
    partial = ExperimentPlan.model_validate(raw, context={"measured_rates": {"cvr": 0.04}})
    assert partial.baseline_source == "assumed" and len(partial.claims()) == 1
    claimed = [{**e, "baseline_measured": True} for e in raw["experiments"]]  # a model's claim
    honest = ExperimentPlan.model_validate({"experiments": claimed}, context={"measured_rates": {}})
    assert honest.baseline_source == "assumed"  # the agent path resets every flag
    reread = ExperimentPlan.model_validate(measured.model_dump())  # no context: keeps flags
    assert reread.baseline_source == "measured"
    assert "Baselines are assumptions" in assumed.to_markdown()


def test_experiment_designer_takes_baselines_from_performance() -> None:
    performance = PerformanceReport(
        source="ads.csv",
        rows=parse_performance_csv(PERFORMANCE_CSV),
        total=totals(parse_performance_csv(PERFORMANCE_CSV)),
        summary="s",
        insights=["a", "b"],
        recommendations=["c", "d"],
    )
    ctx, _ = run_context()
    inputs = {
        "brief": artifact(BRIEF_KIND, BRIEF),
        "performance": artifact(PERFORMANCE_KIND, performance),
    }
    plan = ExperimentDesignerAgent().run(inputs, ctx).artifact.as_model(ExperimentPlan)
    assert plan.baseline_source == "measured"
    assert {e.baseline_rate for e in plan.experiments} == {0.0615, 0.0433}


def test_cro_checklist_is_computed_and_advice_prioritised() -> None:
    page = LandingPage.model_validate(offline_answer("landing_page"))
    ctx, _ = run_context()
    advice = CroAdvisorAgent().run({"landing": artifact(LANDING_KIND, page)}, ctx).artifact
    result = advice.as_model(CroAdvice)
    checks = {c.name: c.passed for c in result.checks}
    assert checks["proof_supplied"] is False and checks["benefits"] is True
    assert result.score == round(sum(checks.values()) / len(checks), 3)
    assert [r.impact for r in result.recommendations] == ["high", "medium"]
    reordered = CroAdvice(
        checks=[],
        score=0.5,
        recommendations=[
            {"change": "a", "reason": "r", "impact": "low"},  # type: ignore[list-item]
            {"change": "b", "reason": "r", "impact": "high"},
        ],
    )
    assert [r.change for r in reordered.recommendations] == ["b", "a"]


def test_the_performance_review_measures_only_with_data() -> None:
    engine = simulated_engine()
    template = get_template("performance-review")
    without = engine.start(template, {"brief": BRIEF})
    assert without.ok and without.record.steps["performance"].skip_reason is not None
    documents = (SourceDocument(name="ads.csv", content=PERFORMANCE_CSV),)
    with_data = engine.start(
        template, {"brief": BRIEF, "sources": SourceBundle(documents=documents)}
    )
    assert with_data.ok
    plan = with_data.record.outputs()["experiments"].as_model(ExperimentPlan)
    assert plan.baseline_source == "measured"
