"""What a form can offer for the optional fields of a brief (ADR-058)."""

from __future__ import annotations

from collections.abc import Callable
from typing import get_args

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ...domain.brief import OBJECTIVES, Currency, Objective
from ...domain.notes import RuleState
from ...domain.scope import Scope
from ...services.text_check import languages


class ObjectiveInfo(BaseModel):
    id: Objective
    name: str
    result: str = Field(description="What a campaign with this objective achieves.")


class LanguageInfo(BaseModel):
    tag: str = Field(description="For the brief, e.g. `it` or `pt-BR`.")
    name: str
    word_rules: RuleState = Field(
        description="Whether code looks for risky claims in this language. `off`: the rules are "
        "written, but nobody who speaks it has read them yet. `none`: only a person can check."
    )


class BriefOptions(BaseModel):
    objectives: list[ObjectiveInfo]
    currencies: list[str]
    languages: list[LanguageInfo] = Field(
        description="By name. A brief also takes one of these with another region, e.g. `es-AR`."
    )


def add_routes(router: APIRouter, caller: Callable[..., Scope]) -> None:
    @router.get("/brief-options", response_model=BriefOptions, tags=["campaigns"])
    def brief_options(scope: Scope = Depends(caller)) -> BriefOptions:
        """The objectives, currencies and languages that a brief can name."""
        return BriefOptions(
            objectives=[
                ObjectiveInfo(id=id_, name=meaning.name, result=meaning.result)
                for id_, meaning in OBJECTIVES.items()
            ],
            currencies=list(get_args(Currency)),
            languages=[
                LanguageInfo.model_validate(language, from_attributes=True)
                for language in languages()
            ],
        )
