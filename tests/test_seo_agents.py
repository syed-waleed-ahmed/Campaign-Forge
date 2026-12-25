"""Keyword volumes from user data, and on-page checks computed by code."""

from __future__ import annotations

import pytest

from campaign_forge.agents.library import KeywordResearchAgent, SeoOptimizerAgent
from campaign_forge.agents.schemas import (
    ARTICLE_KIND,
    BRIEF_KIND,
    KEYWORDS_KIND,
    Article,
    KeywordPlan,
    SeoAudit,
    keyword_volumes,
    seo_checks,
)
from campaign_forge.exceptions import AgentError
from campaign_forge.orchestration import get_template
from campaign_forge.orchestration.factory import simulated_engine

from .agent_helpers import BRIEF, artifact, offline_answer, run_context, sources_of


def test_keyword_volumes_come_only_from_user_data() -> None:
    raw = offline_answer("keyword_research")
    raw["clusters"][0]["volumes"] = {"best ecosip bottle": 999999}  # a model guess
    plan = KeywordPlan.model_validate(raw, context={"keyword_volumes": {}})
    assert all(c.volumes == {} for c in plan.clusters) and plan.volume_source.startswith("none")
    supplied = KeywordPlan.model_validate(
        raw, context={"keyword_volumes": {"best ecosip bottle": 1200}, "volume_source": "user CSV"}
    )
    assert supplied.clusters[0].volumes == {"best ecosip bottle": 1200}
    assert "best ecosip bottle (1,200)" in supplied.to_markdown()
    assert keyword_volumes('keyword,volume\nA,"3,400"\nB,n/a') == {"a": 3400}
    assert keyword_volumes("term,clicks\nA,1") == {}

    ctx, _ = run_context()
    sources = sources_of(("kw.csv", "keyword,volume\nbest ecosip bottle,880"))
    output = KeywordResearchAgent().run(
        {"brief": artifact(BRIEF_KIND, BRIEF), "sources": sources}, ctx
    )
    with_csv = output.artifact.as_model(KeywordPlan)
    assert with_csv.clusters[0].volumes == {"best ecosip bottle": 880}
    assert with_csv.volume_source == "user CSV: kw.csv" and "volumes from" in output.notes[0]


def test_on_page_checks_are_computed_by_code() -> None:
    body = "Intro about insulated bottles.\n\n## Insulated bottles\n\ntext\n\n## Care\n\nmore"
    checks = {
        c.name: c
        for c in seo_checks("Insulated bottles guide for hikers", "", body, "insulated bottles")
    }
    assert checks["title_length"].passed and not checks["meta_description"].passed
    assert checks["subheadings"].passed and not checks["word_count"].passed
    assert checks["keyword_in_subheading"].passed and checks["keyword_early"].passed
    assert len(seo_checks("t", "m", body, None)) == 4


def test_the_audit_scores_an_article_or_the_users_own_page() -> None:
    ctx, _ = run_context()
    article = Article.model_validate(
        {
            "title": "How to choose an insulated bottle",
            "meta_description": "m" * 100,
            "target_keyword": "insulated bottle",
            "sections": [{"heading": "Why an insulated bottle", "body": "insulated bottle " * 10}],
        }
    )
    audit = SeoOptimizerAgent().run({"article": artifact(ARTICLE_KIND, article)}, ctx)
    result = audit.artifact.as_model(SeoAudit)
    assert result.target_keyword == "insulated bottle" and 0 < result.score < 1
    assert result.recommendations and "checks failed" in audit.notes[0]

    page = sources_of(("page.md", "# EcoSip landing\n\nBuy EcoSip today."))
    keywords = artifact(
        KEYWORDS_KIND, KeywordPlan.model_validate(offline_answer("keyword_research"))
    )
    from_page = SeoOptimizerAgent().run({"sources": page, "keywords": keywords}, run_context()[0])
    assert from_page.artifact.as_model(SeoAudit).page == "page.md"
    with pytest.raises(AgentError, match="article or your own page"):
        SeoOptimizerAgent().run({}, run_context()[0])


def test_the_seo_content_pack_targets_the_keywords_it_researched() -> None:
    engine = simulated_engine()
    result = engine.start(get_template("seo-content-pack"), {"brief": BRIEF})
    assert result.ok and set(result.record.outputs()) == {
        "keywords",
        "plan",
        "article",
        "audit",
        "safety",
    }
    assert result.record.outputs()["article"].as_model(Article).target_keyword
