"""Contracts of longer content: landing page, product copy, repurposed pieces and articles."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationInfo, model_validator

from ..fields import (
    Bullet,
    ButtonText,
    FieldProblems,
    LeftOut,
    Long,
    MetaDescription,
    OnBrand,
    PageTitle,
    ProductTitle,
    SearchTitle,
    Short,
    Text,
    banned_in,
    from_model,
    item_places,
    left_out_markdown,
    may_leave_out,
    prose,
    word_count,
)
from .content import X_POST_LIMIT

LANDING_KIND = "content.landing_page@1"
PRODUCT_COPY_KIND = "content.product_descriptions@1"
REPURPOSED_KIND = "content.repurposed@1"
ARTICLE_KIND = "content.article@1"
_PLACEHOLDER_RE = re.compile(r"^\[.+\]$", re.DOTALL)


class Benefit(BaseModel):
    title: Short
    text: Text


class ProofPoint(BaseModel):
    kind: Literal["testimonial", "statistic", "guarantee", "feature"]
    text: Text

    @model_validator(mode="after")
    def _no_invented_proof(self, info: ValidationInfo) -> ProofPoint:
        """Only for the answer of a model: a person replaces the placeholder with the real one."""
        if (
            from_model(info)
            and self.kind in ("testimonial", "statistic")
            and not _PLACEHOLDER_RE.match(self.text)
        ):
            raise ValueError(
                f"a {self.kind} must be a bracketed placeholder such as "
                f"'[Customer {self.kind} to be supplied]'; never invent one"
            )
        return self


class FaqItem(BaseModel):
    question: Short
    answer: Text


class LandingPage(OnBrand):
    headline: PageTitle
    subheadline: Text
    benefits: list[Benefit] = Field(min_length=3, max_length=6)
    proof: list[ProofPoint] = Field(min_length=1, max_length=5)
    faq: list[FaqItem] = Field(min_length=3, max_length=6)
    cta_text: Short
    cta_button: ButtonText

    def digest(self) -> str:
        return (
            f"Landing page: {self.headline!r}; {len(self.benefits)} benefits, "
            f"{len(self.faq)} FAQs; CTA {self.cta_button!r}"
        )

    def to_markdown(self) -> str:
        benefits = "\n".join(f"- **{b.title}:** {b.text}" for b in self.benefits)
        proof = "\n".join(f"- ({p.kind}) {p.text}" for p in self.proof)
        faq = "\n".join(f"**{f.question}**\n\n{f.answer}\n" for f in self.faq)
        return (
            f"### {self.headline}\n\n{self.subheadline}\n\n**[{self.cta_button}]** "
            f"{self.cta_text}\n\n**Benefits:**\n{benefits}\n\n**Proof:**\n{proof}\n\n"
            f"**FAQ:**\n\n{faq}"
        )


class ProductDescriptions(OnBrand):
    title: ProductTitle
    short_description: MetaDescription
    long_description: Long
    bullets: list[Bullet] = Field(min_length=3, max_length=7)
    seo_title: SearchTitle
    meta_description: MetaDescription

    def digest(self) -> str:
        return f"Product copy: {self.title!r}; {len(self.bullets)} bullets"

    def to_markdown(self) -> str:
        bullets = "\n".join(f"- {b}" for b in self.bullets)
        return (
            f"**{self.title}**\n\n{self.short_description}\n\n{self.long_description}\n\n"
            f"{bullets}\n\n**SEO title:** {self.seo_title}\n\n"
            f"**Meta description:** {self.meta_description}"
        )


#: Character limits per repurposed format (an X thread's limit applies per post).
REPURPOSE_LIMITS: dict[str, int] = {
    "x_thread": X_POST_LIMIT,
    "linkedin_post": 3000,
    "instagram_caption": 2200,
    "newsletter_blurb": 1200,
    "video_script": 2500,
    "faq": 2500,
}
RepurposeFormat = Literal[
    "x_thread", "linkedin_post", "instagram_caption", "newsletter_blurb", "video_script", "faq"
]


class RepurposedPiece(BaseModel):
    format: RepurposeFormat
    content: Long

    def problem(self) -> str:
        """Why the platform would refuse this piece ("" when it fits)."""
        limit = REPURPOSE_LIMITS[self.format]
        if self.format == "x_thread":
            posts = [p.strip() for p in self.content.split("\n\n") if p.strip()]
            for number, post in enumerate(posts, start=1):
                if len(post) > limit:
                    return (
                        f"x_thread post {number} is {len(post)} characters; X allows {limit}. "
                        "Separate posts with a blank line."
                    )
        elif len(self.content) > limit:
            return f"{self.format} is {len(self.content)} characters; limit {limit}"
        return ""


#: Fewer pieces than this are refused, also when others were left out.
MIN_PIECES = 3


class RepurposedContent(BaseModel):
    source: Short
    pieces: list[RepurposedPiece] = Field(min_length=MIN_PIECES, max_length=6)
    left_out: LeftOut = Field(default_factory=list)

    @model_validator(mode="after")
    def _within_limits(self, info: ValidationInfo) -> RepurposedContent:
        found = [(p, p.problem() or self._off_brand(p, info)) for p in self.pieces]
        problems = [problem for _, problem in found if problem]
        if problems:
            kept = [p for p, problem in found if not problem]
            if not may_leave_out(info) or len(kept) < MIN_PIECES:
                raise FieldProblems(
                    "; ".join(problems),
                    item_places(
                        "pieces",
                        self.pieces,
                        info,
                        lambda p: {"content": p.problem()} if p.problem() else {},
                    ),
                )
            self.pieces, self.left_out = kept, problems
        return self

    @staticmethod
    def _off_brand(piece: RepurposedPiece, info: ValidationInfo) -> str:
        problem = banned_in(piece, info)
        return f"{piece.format} {problem}" if problem else ""

    @model_validator(mode="after")
    def _distinct_formats(self) -> RepurposedContent:
        formats = [p.format for p in self.pieces]
        if len(set(formats)) != len(formats):
            raise FieldProblems(
                "each format may appear only once",
                [
                    (f"pieces.{index}.format", "each format may appear only once")
                    for index, name in enumerate(formats)
                    if name in formats[:index]
                ],
            )
        return self

    def digest(self) -> str:
        return f"Repurposed {self.source!r} into: {', '.join(p.format for p in self.pieces)}"

    def to_markdown(self) -> str:
        pieces = [
            f"**{p.format.replace('_', ' ').title()}:**\n\n{prose(p.content)}" for p in self.pieces
        ]
        return "\n\n".join([f"**Source:** {self.source}", *pieces]) + left_out_markdown(
            self.left_out
        )


class OutlineSection(BaseModel):
    heading: Short
    points: list[Short] = Field(min_length=1, max_length=5)


class ArticleOutline(OnBrand):
    title: PageTitle
    meta_description: MetaDescription
    sections: list[OutlineSection] = Field(min_length=3, max_length=6)


class ArticleSection(BaseModel):
    heading: Short
    #: Markdown. A section is as long as its writer wants.
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Article(BaseModel):
    title: PageTitle
    meta_description: MetaDescription
    target_keyword: str | None = None
    sections: list[ArticleSection] = Field(min_length=1, max_length=100)
    word_count: int = 0

    @model_validator(mode="after")
    def _count(self) -> Article:
        self.word_count = word_count(self.markdown_body())
        return self

    def markdown_body(self) -> str:
        return "\n\n".join(f"## {s.heading}\n\n{s.body}" for s in self.sections)

    def digest(self) -> str:
        return f"Article {self.title!r}: {len(self.sections)} sections, {self.word_count} words"

    def to_markdown(self) -> str:
        keyword = f"\n\n**Target keyword:** {self.target_keyword}" if self.target_keyword else ""
        return f"# {self.title}\n\n_{self.meta_description}_{keyword}\n\n{self.markdown_body()}"
