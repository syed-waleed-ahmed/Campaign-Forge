"""Content for pages and other channels: landing page, product copy, repurposing, articles.

* ``landing_page`` may use testimonials and statistics only as bracketed placeholders. The
  contract rejects invented ones.
* ``product_description`` limits are contract rules (the SEO title stays within 60 characters,
  and so on).
* ``repurposer`` works from the campaign's core copy or from the user's own text.
* ``blog_writer`` writes outline-first, then one section per call, so each call fits a free
  tier's per-request output cap.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from ...core.agent import AgentCategory, AgentOutput, InputSpec
from ...core.context import RunContext
from ...domain.artifacts import Artifact
from ...domain.sources import Room
from ...exceptions import AgentError, OutputParsingError
from ...models import CampaignBrief
from ...providers.base import CompletionRequest, CompletionResponse, StructuredResult
from ...security.untrusted import with_untrusted_policy
from ..brief_rules import SELLING, WRITING, writing_rules
from ..fields import BANNED_TERMS, refused_words
from ..schemas import (
    ARTICLE_KIND,
    LANDING_KIND,
    PRODUCT_COPY_KIND,
    REPURPOSE_LIMITS,
    REPURPOSED_KIND,
    SEO_PLAN_KIND,
    Article,
    ArticleOutline,
    ArticleSection,
    KeywordPlan,
    LandingPage,
    OutlineSection,
    ProductDescriptions,
    RepurposedContent,
    SeoContentPlan,
)
from .common import (
    BRIEF_WITH_TONE,
    COPY,
    JSON_ONLY,
    OPTIONAL_AUDIENCE,
    OPTIONAL_BRAND,
    OPTIONAL_COPY,
    OPTIONAL_KEYWORDS,
    OPTIONAL_POSITIONING,
    OPTIONAL_SOURCES,
    StructuredAgent,
    agent_output,
    banned_terms,
    brand_rule,
    brief_of,
    context,
    framed_brand,
    framed_brief,
    framed_sources,
    make_spec,
    named,
    product_rule,
    shared_sources,
    source_notes,
    with_options,
)

_SEO_PLAN = InputSpec(name="plan", kind=SEO_PLAN_KIND, required=False)
#: What every request for an article has of the user's sources: they are sent each time.
_ARTICLE_ROOM = Room(limit=3000)
_ARTICLE_SOURCES = OPTIONAL_SOURCES.model_copy(update={"room": _ARTICLE_ROOM})
#: The length asked for, in words, and the length below which an answer is refused.
_SECTION_WORDS = (150, 260)
_MIN_SECTION_WORDS = 40


class LandingPageAgent(StructuredAgent):
    spec = make_spec(
        "landing_page",
        "Landing page",
        "Landing-page copy: hero, benefits, proof (placeholders, never invented), FAQ, CTA.",
        category=AgentCategory.CONTENT,
        inputs=(
            with_options(BRIEF_WITH_TONE, *SELLING),
            COPY,
            OPTIONAL_POSITIONING,
            OPTIONAL_AUDIENCE,
            OPTIONAL_BRAND,
        ),
        output_kind=LANDING_KIND,
        capabilities=("landing_pages", "conversion_copy"),
        rubric=("on_brief", "clarity", "persuasiveness", "tone_match"),
        max_tokens=1400,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[LandingPage]] = LandingPage
    role = (
        "You are a conversion copywriter. You write landing pages with one clear promise, "
        "concrete benefits and a single call to action, and you never invent proof."
    )
    shape = (
        '{"headline": "...", "subheadline": "...", "benefits": [{"title": "...", "text": "..."}], '
        '"proof": [{"kind": "testimonial", "text": "[Customer quote to be supplied]"}], '
        '"faq": [{"question": "...", "answer": "..."}], "cta_text": "...", "cta_button": "..."}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        brief = brief_of(inputs)
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'copy', 'positioning', 'audience')}\n\n"
            f"Task: write the landing page for {named(brief.product_name)} in a "
            f"{named(brief.tone)} tone: a headline of at most 70 characters, a subheadline, "
            "3-5 benefits, 1-3 proof points, 3-5 FAQs, a CTA sentence and a button label of at "
            "most 30 characters. Proof of kind 'testimonial' or 'statistic' must be a bracketed "
            "placeholder such as "
            "'[Customer quote to be supplied]'; use 'guarantee' or 'feature' only for facts the "
            "brief states. "
            f"{product_rule('the brief and the core copy')}"
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)


class ProductDescriptionAgent(StructuredAgent):
    spec = make_spec(
        "product_description",
        "Product description",
        "Product title, short and long descriptions, bullets, SEO title and meta description "
        "within marketplace limits.",
        category=AgentCategory.CONTENT,
        inputs=(
            with_options(BRIEF_WITH_TONE, *WRITING),
            OPTIONAL_COPY,
            OPTIONAL_POSITIONING,
            OPTIONAL_BRAND,
        ),
        output_kind=PRODUCT_COPY_KIND,
        capabilities=("product_descriptions", "ecommerce"),
        rubric=("on_brief", "clarity", "persuasiveness", "platform_fit"),
        max_tokens=1000,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[ProductDescriptions]] = ProductDescriptions
    role = (
        "You are an e-commerce copywriter. You describe products accurately and persuasively "
        "within marketplace limits, using only facts from the brief."
    )
    shape = (
        '{"title": "...", "short_description": "...", "long_description": "...", '
        '"bullets": ["..."], "seo_title": "...", "meta_description": "..."}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'copy', 'positioning')}\n\n"
            "Task: write product-page copy: a title (max 150 characters), a short description "
            "(max 160), a long description (one or two paragraphs), 3-6 bullets (max 200 each), "
            "an SEO title (max 60) and a meta description (max 160). "
            f"{product_rule('the brief')}"
        )

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)


class RepurposerAgent(StructuredAgent):
    spec = make_spec(
        "repurposer",
        "Repurposer",
        "Turns the campaign's core copy or your own text into other formats within each "
        "platform's limits.",
        category=AgentCategory.CONTENT,
        inputs=(
            with_options(BRIEF_WITH_TONE, *WRITING),
            OPTIONAL_COPY,
            OPTIONAL_SOURCES,
            OPTIONAL_BRAND,
        ),
        output_kind=REPURPOSED_KIND,
        capabilities=("content_repurposing",),
        rubric=("on_brief", "platform_fit", "variety", "tone_match"),
        max_tokens=1500,
        reviewable=True,
        prompt_version="2",
    )
    output_model: ClassVar[type[RepurposedContent]] = RepurposedContent
    role = (
        "You are a content strategist who adapts one piece of content to many channels "
        "without changing its facts."
    )
    shape = (
        '{"source": "...", "pieces": [{"format": "x_thread", "content": "post one\\n\\npost two"}, '
        '{"format": "linkedin_post", "content": "..."}]}'
    )

    def task(self, inputs: Mapping[str, Artifact]) -> str:
        formats = ", ".join(REPURPOSE_LIMITS)
        return (
            f"Campaign brief:\n{framed_brief(inputs)}\n\n"
            f"{framed_brand(inputs)}{context(inputs, 'copy')}\n\n{framed_sources(inputs)}"
            "Task: repurpose the source material above (your notes take priority over the core "
            f"copy) into 3-5 different formats from: {formats}. Keep every fact unchanged. In an "
            "x_thread, separate posts with a blank line and keep each under 280 characters. Set "
            "'source' to a short description of what you repurposed. "
            f"{product_rule('the brief and the source material above')}"
        )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        if "copy" not in inputs and "sources" not in inputs:
            raise AgentError(self.spec.id, "needs the core copy or your own text to repurpose")
        return self.produce(inputs, ctx, notes=source_notes(inputs))

    def notes(self, value: Any) -> tuple[str, ...]:
        return (value.digest(),)


class BlogWriterAgent:
    """A long-form article: one outline call, then one call per section (free-tier friendly)."""

    spec = make_spec(
        "blog_writer",
        "Blog writer",
        "Long-form article written outline-first, then section by section.",
        category=AgentCategory.CONTENT,
        inputs=(
            with_options(BRIEF_WITH_TONE, *WRITING),
            OPTIONAL_KEYWORDS,
            _SEO_PLAN,
            _ARTICLE_SOURCES,
            OPTIONAL_BRAND,
        ),
        output_kind=ARTICLE_KIND,
        capabilities=("blog_posts", "long_form", "articles"),
        rubric=("on_brief", "clarity", "depth", "structure"),
        max_tokens=700,
        # An outline and up to 6 sections, each with one rewrite.
        max_calls=14,
        prompt_version="3",
    )

    def run(self, inputs: Mapping[str, Artifact], ctx: RunContext) -> AgentOutput:
        keyword, topic = _assignment(inputs)
        focus = f" Target keyword: {keyword!r}; use it naturally." if keyword else ""
        sources, cuts = shared_sources(inputs, _ARTICLE_ROOM)
        material = f"Campaign brief:\n{framed_brief(inputs)}\n\n{framed_brand(inputs)}{sources}"
        brief = brief_of(inputs)
        focus = f"{focus}{brand_rule(inputs)}{writing_rules(brief)}"
        refused = {BANNED_TERMS: banned_terms(inputs), **brief.given()}
        outline = self._outline(ctx, brief, material, f"{topic}{focus}", refused)
        plan = outline.value
        responses: list[CompletionResponse] = list(outline.responses)
        sections = []
        for section in plan.sections:
            written = self._write_section(ctx, material, plan.title, section, focus, refused)
            responses.extend(written)
            sections.append(ArticleSection(heading=section.heading, body=written[-1].text.strip()))
        article = Article(
            title=plan.title,
            meta_description=plan.meta_description,
            target_keyword=keyword,
            sections=sections,
        )
        notes = (*cuts, article.digest())
        return agent_output(self.spec, article, responses, notes=notes, language=brief.language)

    def _outline(
        self,
        ctx: RunContext,
        brief: CampaignBrief,
        material: str,
        focus: str,
        refused: dict[str, Any],
    ) -> StructuredResult[ArticleOutline]:
        system = with_untrusted_policy(
            "You are a senior content writer. You write useful, specific articles for real "
            f"readers, not filler. {JSON_ONLY}"
        )
        user = (
            f"{material}Task: outline a helpful blog article related to "
            f"{named(brief.product_name)} for {named(brief.target_audience)}. {focus} Give a title "
            "(max 70 characters), a meta description (max 160) and 3-5 sections, each with "
            'a heading and 1-4 points.\n\nReturn ONLY a JSON object: {"title": "...", '
            '"meta_description": "...", "sections": [{"heading": "...", "points": ["..."]}]}'
        )
        return ctx.complete_structured(
            self.spec,
            CompletionRequest.from_prompts(system, user),
            ArticleOutline,
            validation_context=refused,
        )

    def _write_section(
        self,
        ctx: RunContext,
        material: str,
        title: str,
        section: OutlineSection,
        focus: str,
        refused: dict[str, Any],
    ) -> list[CompletionResponse]:
        """The model calls behind one section; the last one holds the text."""
        system = with_untrusted_policy(
            "You are a senior content writer. Write plain Markdown paragraphs (no headings, no "
            "JSON). Be specific and only claim what the brief and sources support."
        )
        low, high = _SECTION_WORDS
        user = (
            f"{material}Article: {title}\nSection: {section.heading}\nPoints to cover: "
            f"{'; '.join(section.points)}.{focus}\n\nWrite this section only, in {low}-{high} "
            "words."
        )
        responses = [ctx.complete(self.spec, CompletionRequest.from_prompts(system, user))]
        if problem := self._problem(responses[0].text, refused):
            ctx.budget.charge_repair()
            again = f"{user}\n\nYour previous answer {problem}. Write the section again."
            responses.append(ctx.complete(self.spec, CompletionRequest.from_prompts(system, again)))
            if problem := self._problem(responses[1].text, refused):
                raise OutputParsingError(self.spec.id, f"section {section.heading!r} {problem}")
        return responses

    @staticmethod
    def _problem(text: str, refused: dict[str, Any]) -> str:
        words = len(text.split())
        if words < _MIN_SECTION_WORDS:
            return f"is too short ({words} words)"
        return refused_words(text, refused)


def _assignment(inputs: Mapping[str, Artifact]) -> tuple[str | None, str]:
    """The keyword to target and the planned piece to write, as far as the inputs name them."""
    if "plan" in inputs:
        first = inputs["plan"].as_model(SeoContentPlan).pieces[0]
        planned = "; ".join(first.outline)
        topic = f"Write the planned piece {first.title!r} (outline: {planned})."
        return first.target_keyword, topic
    if "keywords" in inputs:
        return inputs["keywords"].as_model(KeywordPlan).primary_keyword, ""
    return None, ""
