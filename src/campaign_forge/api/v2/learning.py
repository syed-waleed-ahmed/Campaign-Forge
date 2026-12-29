"""The endpoints for what people changed in the texts, and what follows from it (ADR-067)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ...domain.scope import Scope
from ...services import Platform
from ...services.learning import MIN_SAMPLE, BrandSuggestions, LearningReport


class WritingInfo(BaseModel):
    agent_id: str
    agent: str
    prompt_version: str
    models: list[str]
    approved: int = Field(description="Approved texts of this agent and prompt version.")
    unchanged: int = Field(description="Those of them in which no word was changed.")
    written_again: int = Field(description="Texts that were written again and never approved.")
    words: int = Field(description="The words of the approved texts as the agent wrote them.")
    kept: int = Field(description="How many of these words are in the approved versions.")
    share: float | None = Field(
        description="`kept` of `words` (0-1). Empty with fewer than `needed` approved texts."
    )


class CriticInfo(BaseModel):
    kind: str
    title: str
    texts: int = Field(description="Texts that the critic judged and a person decided about.")
    passed_kept: int = Field(description="Passed, and approved with at most small changes.")
    passed_changed: int = Field(description="Passed, but changed a lot or written again.")
    failed_kept: int = Field(description="Not passed, but approved with at most small changes.")
    failed_changed: int = Field(description="Not passed, and changed a lot or written again.")
    disagreements: int = Field(description="`passed_changed` and `failed_kept` together.")
    often: bool | None = Field(
        description="Whether these are more than half. Empty with fewer than `needed` texts."
    )


class LearningInfo(BaseModel):
    needed: int = Field(description="How many texts a share or a verdict needs.")
    writing: list[WritingInfo]
    critic: list[CriticInfo]


class ExampleInfo(BaseModel):
    campaign_id: str
    campaign: str
    content_id: str
    title: str
    version: int = Field(description="The version that the agent wrote.")
    approved_version: int


class SuggestionInfo(BaseModel):
    term: str
    texts: int = Field(description="Approved texts from which it was taken out.")
    seen_in: int = Field(description="Approved texts that had it when they were written.")
    campaigns: int
    examples: list[ExampleInfo]


class SuggestionList(BaseModel):
    edited: int = Field(description="Approved texts of the brand from which words were removed.")
    needed: int = Field(description="From so many of them a word has to be gone.")
    suggestions: list[SuggestionInfo]


class SuggestionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str = Field(min_length=1, max_length=60, description="A `term` that is suggested now.")
    decision: Literal["accept", "reject"] = Field(
        description="`accept` adds it to the banned terms of the brand."
    )


def _learning_info(report: LearningReport) -> LearningInfo:
    return LearningInfo(
        needed=MIN_SAMPLE,
        writing=[
            WritingInfo(
                agent_id=row.agent_id,
                agent=row.agent,
                prompt_version=row.prompt_version,
                models=sorted(row.models),
                approved=row.approved,
                unchanged=row.unchanged,
                written_again=row.again,
                words=row.words,
                kept=row.kept,
                share=row.share,
            )
            for row in report.writing
        ],
        critic=[
            CriticInfo(
                kind=row.kind,
                title=row.title,
                texts=row.texts,
                passed_kept=row.passed_kept,
                passed_changed=row.passed_changed,
                failed_kept=row.failed_kept,
                failed_changed=row.failed_changed,
                disagreements=row.disagreements,
                often=row.often,
            )
            for row in report.critic
        ],
    )


def _suggestion_list(view: BrandSuggestions) -> SuggestionList:
    return SuggestionList(
        edited=view.edited,
        needed=view.needed,
        suggestions=[
            SuggestionInfo(
                term=found.term,
                texts=found.texts,
                seen_in=found.seen_in,
                campaigns=found.campaigns,
                examples=[
                    ExampleInfo(
                        campaign_id=example.campaign_id,
                        campaign=example.campaign,
                        content_id=example.item_id,
                        title=example.title,
                        version=example.generated,
                        approved_version=example.approved,
                    )
                    for example in found.examples
                ],
            )
            for found in view.suggestions
        ],
    )


def add_routes(router: APIRouter, platform: Platform, caller: Callable[..., Scope]) -> None:
    learning = platform.learning
    suggestions = "/brands/{brand_id}/suggestions"

    @router.get("/learning", response_model=LearningInfo, tags=["learning"])
    def get_learning(scope: Scope = Depends(caller)) -> LearningInfo:
        """How much of the generated texts was kept, for each agent and prompt version, and how
        often the critic and you disagreed. Counted by code. No model is called."""
        return _learning_info(learning.report(scope))

    @router.get(suggestions, response_model=SuggestionList, tags=["learning"])
    def list_suggestions(brand_id: str, scope: Scope = Depends(caller)) -> SuggestionList:
        """Words that you keep taking out of the texts of a brand."""
        return _suggestion_list(learning.suggestions(scope, brand_id))

    @router.post(suggestions, response_model=SuggestionList, tags=["learning"])
    def answer_suggestion(
        brand_id: str, body: SuggestionAnswer, scope: Scope = Depends(caller)
    ) -> SuggestionList:
        """Ban a suggested word, or reject it. It is not suggested again."""
        accept = body.decision == "accept"
        return _suggestion_list(learning.answer(scope, brand_id, body.term, accept=accept))
