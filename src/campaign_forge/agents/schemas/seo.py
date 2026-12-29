"""Contracts of the SEO agents: keywords, content plan and on-page audit."""

from __future__ import annotations

import re
from contextlib import suppress
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from ...domain.tables import decimal_mark, parse_whole_number, read_table
from ..fields import (
    ByCode,
    ChecklistItem,
    Keyword,
    PageTitle,
    Short,
    Text,
    cell,
    checklist_markdown,
    context_of,
    failed_checks,
    word_count,
)

KEYWORDS_KIND = "seo.keywords@1"
SEO_PLAN_KIND = "seo.content_plan@1"
SEO_AUDIT_KIND = "seo.audit@1"
Intent = Literal["informational", "commercial", "transactional", "navigational"]


class KeywordCluster(BaseModel):
    name: Short
    intent: Intent
    keywords: list[Keyword] = Field(min_length=2, max_length=10)
    #: Monthly volumes, filled by code from the user's CSV only.
    volumes: ByCode[dict[str, int]] = Field(default_factory=dict)


class KeywordPlan(BaseModel):
    seed_keywords: list[Keyword] = Field(min_length=1, max_length=8)
    clusters: list[KeywordCluster] = Field(min_length=2, max_length=8)
    volume_source: ByCode[str] = "none: no keyword data was supplied"

    @model_validator(mode="after")
    def _volumes_from_user_data_only(self, info: ValidationInfo) -> KeywordPlan:
        # The agent always passes "keyword_volumes" (empty without a CSV), so whatever the
        # model wrote, volumes come only from the user's data. Re-reading a stored
        # artifact (no context) keeps what code filled in before.
        context = context_of(info)
        if "keyword_volumes" in context:
            supplied: dict[str, int] = context["keyword_volumes"] or {}
            for cluster in self.clusters:
                cluster.volumes = {
                    k: supplied[k.casefold()] for k in cluster.keywords if k.casefold() in supplied
                }
            source = context.get("volume_source")
            self.volume_source = (
                str(source) if supplied and source else "none: no keyword data was supplied"
            )
        return self

    @property
    def primary_keyword(self) -> str:
        return str(self.clusters[0].keywords[0])

    def digest(self) -> str:
        clusters = "; ".join(f"{c.name} ({c.intent})" for c in self.clusters)
        return f"Keywords: {clusters}. Volumes: {self.volume_source}"

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {cell(c.name)} | {c.intent} | "
            + cell(
                ", ".join(f"{k} ({c.volumes[k]:,})" if k in c.volumes else k for k in c.keywords)
            )
            + " |"
            for c in self.clusters
        )
        return (
            f"**Seed keywords:** {', '.join(self.seed_keywords)}\n\n"
            "| Cluster | Intent | Keywords (monthly volume where supplied) |\n| --- | --- | --- |\n"
            f"{rows}\n\nVolume data: {self.volume_source}."
        )


def keyword_volumes(text: str) -> dict[str, int]:
    """Keyword volumes from a user CSV with ``keyword`` and ``volume`` columns."""
    try:
        separator, table = read_table(text)
    except ValueError:
        return {}
    header = [name.casefold() for name in table[0]] if table else []
    key = next((header.index(n) for n in ("keyword", "query", "term") if n in header), None)
    names = ("volume", "search volume", "monthly volume")
    volume = next((header.index(n) for n in names if n in header), None)
    if key is None or volume is None:
        return {}
    cells = [(row[key], row[volume]) for row in table[1:] if len(row) > max(key, volume)]
    counts = [count for _, count in cells]
    try:
        marks = [decimal_mark(counts, counts, separator)]
    except ValueError:  # written in two ways: use what means the same in both
        marks = [".", ","]
    volumes = {}
    for keyword, cell_text in cells:
        with suppress(ValueError):  # "n/a", or a range such as 1K-10K
            values = {parse_whole_number(cell_text, mark) for mark in marks}
            if keyword and len(values) == 1 and min(values) >= 0:
                volumes[keyword.casefold()] = min(values)
    return volumes


class ContentPiece(BaseModel):
    title: PageTitle
    target_keyword: Short
    intent: Intent
    outline: list[Short] = Field(min_length=3, max_length=8)
    internal_links: list[Short] = Field(default_factory=list, max_length=5)
    #: Computed by code: one piece a week, in the given order.
    week: ByCode[int] = 0


class SeoContentPlan(BaseModel):
    pieces: list[ContentPiece] = Field(min_length=3, max_length=8)

    @model_validator(mode="after")
    def _schedule(self) -> SeoContentPlan:
        for week, piece in enumerate(self.pieces, start=1):
            piece.week = week
        return self

    def digest(self) -> str:
        return f"SEO plan: {len(self.pieces)} pieces over {len(self.pieces)} weeks; first: " + (
            f"{self.pieces[0].title!r}"
        )

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {p.week} | {cell(p.title)} | {cell(p.target_keyword)} | {p.intent} | "
            f"{cell('; '.join(p.outline))} | {cell('; '.join(p.internal_links)) or '-'} |"
            for p in self.pieces
        )
        return (
            "| Week | Title | Keyword | Intent | Outline | Internal links |\n"
            "| --- | --- | --- | --- | --- | --- |\n" + rows
        )


def seo_checks(title: str, meta: str, body: str, keyword: str | None) -> list[ChecklistItem]:
    """Deterministic on-page checks for a page given as a title, a meta description and Markdown."""
    words = word_count(body)
    headings = re.findall(r"^#{2,3}\s+(.+)$", body, re.MULTILINE)
    checks = [
        ChecklistItem(
            name="title_length",
            passed=30 <= len(title) <= 60,
            detail=f"{len(title)} characters (aim for 30-60)",
        ),
        ChecklistItem(
            name="meta_description",
            passed=70 <= len(meta) <= 160,
            detail=f"{len(meta)} characters (aim for 70-160)" if meta else "missing",
        ),
        ChecklistItem(
            name="subheadings",
            passed=len(headings) >= 2,
            detail=f"{len(headings)} subheading(s) (aim for 2 or more)",
        ),
        ChecklistItem(
            name="word_count", passed=words >= 600, detail=f"{words} words (aim for 600+)"
        ),
    ]
    if keyword:
        needle = keyword.casefold()
        paragraphs = [p for p in body.split("\n\n") if p.strip() and not p.lstrip().startswith("#")]
        first = paragraphs[0].casefold() if paragraphs else ""
        hits = body.casefold().count(needle)
        in_title = needle in title.casefold()
        in_heading = any(needle in heading.casefold() for heading in headings)
        density = hits * len(keyword.split()) / words if words else 0.0
        checks += [
            ChecklistItem(
                name="keyword_in_title",
                passed=in_title,
                detail=f"{keyword!r} {'is' if in_title else 'is not'} in the title",
            ),
            ChecklistItem(
                name="keyword_early",
                passed=needle in first,
                detail=f"{'' if needle in first else 'not '}in the first paragraph",
            ),
            ChecklistItem(
                name="keyword_in_subheading",
                passed=in_heading,
                detail=f"in {'a' if in_heading else 'no'} subheading",
            ),
            ChecklistItem(
                name="keyword_density",
                passed=0.005 <= density <= 0.025,
                detail=f"{density:.1%} (aim for 0.5-2.5%)",
            ),
        ]
    return checks


class SeoRecommendations(BaseModel):
    recommendations: list[Text] = Field(min_length=2, max_length=6)


class SeoAudit(BaseModel):
    page: str
    target_keyword: str | None
    checks: list[ChecklistItem]
    score: float = Field(ge=0.0, le=1.0)
    recommendations: list[str]

    def digest(self) -> str:
        return f"SEO audit of {self.page!r}: {self.score:.0%}; failed: {failed_checks(self.checks)}"

    def to_markdown(self) -> str:
        checks = checklist_markdown(self.checks)
        recs = "\n".join(f"- {r}" for r in self.recommendations)
        keyword = f" (keyword: {self.target_keyword})" if self.target_keyword else ""
        return (
            f"**Page:** {self.page}{keyword}\n\n**On-page checks ({self.score:.0%}):**\n{checks}"
            f"\n\n**Recommendations:**\n{recs}"
        )
