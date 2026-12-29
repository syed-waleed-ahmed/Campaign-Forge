"""Landing pages, product copy, repurposed pieces and articles."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from campaign_forge.agents.library import BlogWriterAgent, LandingPageAgent, RepurposerAgent
from campaign_forge.agents.schemas import (
    BRIEF_KIND,
    CORE_COPY_KIND,
    Article,
    LandingPage,
    ProductDescriptions,
    RepurposedContent,
)
from campaign_forge.evaluation.offline import offline_responder
from campaign_forge.exceptions import AgentError, OutputParsingError
from campaign_forge.parsing import LEAVE_OUT
from campaign_forge.providers import CompletionRequest

from .agent_helpers import BRIEF, artifact, offline_answer, run_context, sources_of


def test_landing_page_never_invents_proof() -> None:
    answer = {LEAVE_OUT: False}  # what every answer of a model is checked with
    page = offline_answer("landing_page")
    assert LandingPage.model_validate(page, context=answer).cta_button == "Get yours now"
    page["proof"][0]["text"] = "This bottle changed my life! - Sam"
    with pytest.raises(ValidationError, match="bracketed placeholder"):
        LandingPage.model_validate(page, context=answer)
    page["proof"] = [{"kind": "statistic", "text": "9 out of 10 hikers agree"}]
    with pytest.raises(ValidationError, match="never invent"):
        LandingPage.model_validate(page, context=answer)
    ctx, _ = run_context(json.dumps(page))
    inputs = {
        "brief": artifact(BRIEF_KIND, BRIEF),
        "copy": artifact(CORE_COPY_KIND, offline_answer("copywriter")),
    }
    with pytest.raises(OutputParsingError, match="never invent"):
        LandingPageAgent().run(inputs, ctx)
    # What a person has put in the place of the placeholder is stored and read again.
    assert "9 out of 10" in LandingPage.model_validate(page).to_markdown()
    page = offline_answer("landing_page")
    page["headline"] = "x" * 71
    with pytest.raises(ValidationError, match="at most 70"):
        LandingPage.model_validate(page)


def test_product_copy_limits_are_contract_rules() -> None:
    copy = offline_answer("product_description")
    assert ProductDescriptions.model_validate(copy).digest().startswith("Product copy")
    copy["seo_title"] = "s" * 61
    with pytest.raises(ValidationError, match="at most 60"):
        ProductDescriptions.model_validate(copy)


def test_repurposed_content_respects_platform_limits() -> None:
    content = offline_answer("repurposer")
    assert len(RepurposedContent.model_validate(content).pieces) == 3
    content["pieces"][0]["content"] = "a" * 281
    with pytest.raises(ValidationError, match="post 1 is 281 characters"):
        RepurposedContent.model_validate(content)
    content = offline_answer("repurposer")
    content["pieces"][1]["format"] = "x_thread"
    with pytest.raises(ValidationError, match="only once"):
        RepurposedContent.model_validate(content)
    content["pieces"][1] = {"format": "newsletter_blurb", "content": "n" * 1201}
    content["pieces"][2]["format"] = "faq"
    with pytest.raises(ValidationError, match="newsletter_blurb is 1201"):
        RepurposedContent.model_validate(content)
    with pytest.raises(AgentError, match="core copy or your own text"):
        RepurposerAgent().run({"brief": artifact(BRIEF_KIND, BRIEF)}, run_context()[0])
    ctx, _ = run_context()
    own = {"brief": artifact(BRIEF_KIND, BRIEF), "sources": sources_of(("post.md", "Our story."))}
    assert RepurposerAgent().run(own, ctx).artifact.kind == "content.repurposed@1"


def test_a_repurposed_piece_over_its_limit_does_not_lose_the_others() -> None:
    content = offline_answer("repurposer")
    content["pieces"].append({"format": "newsletter_blurb", "content": "n" * 1201})
    ctx, fake = run_context(json.dumps(content))
    inputs = {
        "brief": artifact(BRIEF_KIND, BRIEF),
        "sources": sources_of(("post.md", "Our story.")),
    }
    output = RepurposerAgent().run(inputs, ctx)
    kept = output.artifact.as_model(RepurposedContent)
    assert len(kept.pieces) == 3 and len(fake.requests) == 2
    assert kept.left_out == ["newsletter_blurb is 1201 characters; limit 1200"]
    assert "newsletter_blurb is 1201 characters" in kept.to_markdown()


def test_blog_writer_outlines_then_writes_each_section() -> None:
    ctx, fake = run_context()
    output = BlogWriterAgent().run({"brief": artifact(BRIEF_KIND, BRIEF)}, ctx)
    article = output.artifact.as_model(Article)
    assert len(article.sections) == 3 and len(fake.requests) == 4  # outline + 3 sections
    assert article.word_count > 300 and article.to_markdown().startswith("# How to choose")
    assert fake.requests[0].json_mode and not fake.requests[1].json_mode

    def short(request: CompletionRequest) -> str:
        if "outline a helpful blog article" in request.messages[-1].content:
            return offline_responder(request)
        return "Too short."

    with pytest.raises(OutputParsingError, match="too short"):
        BlogWriterAgent().run({"brief": artifact(BRIEF_KIND, BRIEF)}, run_context(short)[0])
